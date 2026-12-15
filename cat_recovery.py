"""OM Power rev. 4 CAT recovery. Only the amplifier session worker may advance it."""
from contextlib import contextmanager
import re
import socket
import time
from controls import ACTIVE_TUNE, ANTENNA_BANDS
from profiles import supports_cat_recovery as supported


class Radio:
    """One read-only K4 LAN connection. Never write a frequency or PTT state."""
    def __init__(self):
        self.sock = None
        self.host = None

    def close(self):
        if self.sock:
            self.sock.close()
            self.sock = None

    def read(self, host):
        try:
            if self.host != host:
                self.close()
            if not self.sock:
                self.sock = socket.create_connection((host, 9200), timeout=.45)
                self.host = host
            self.sock.sendall(b'FA;FB;FT;TQ;')
            end = time.monotonic() + .5
            data = b''
            while len(data) < 4096:
                remaining = end - time.monotonic()
                if remaining <= 0:
                    break
                self.sock.settimeout(remaining)
                block = self.sock.recv(1024)
                if not block:
                    break
                data += block
                if data.endswith(b';'):
                    match = re.fullmatch(rb'FA(\d{11});FB(\d{11});FT([01]);TQ([01]);', data)
                    if match:
                        a, b, split, tx = match.groups()
                        return int(b if split == b'1' else a) if tx == b'0' else None
        except OSError:
            pass
        self.close()
        return None


def active_profile(tokens):
    """Rev. 4 J replies. None means no reply yet, empty means unsafe or ambiguous."""
    replies = [t for t in tokens if t.startswith('TCVR') or t in ('NO-CAT', 'NOCAT')]
    if not replies:
        return None
    if len(replies) != 1:
        return ''
    token = replies[0]
    if re.fullmatch(r'TCVR[0-9]+', token):
        number = int(token[4:])
        return '' if number == 11 else f'TCVR{number}'
    if token.startswith('TCVR:'):
        name = token[5:].strip().upper()
        if not re.fullmatch(r'[A-Z0-9][A-Z0-9 .+_/-]*', name):
            return ''
        if re.sub('[^A-Z0-9]', '', name) in ('NOCAT', '11', 'UNKNOWN', 'NONE'):
            return ''
        return 'TCVR:' + name
    return ''


def valid_band(khz):
    return type(khz) is int and any(lo <= khz <= hi for lo, hi in ANTENNA_BANDS)


class Recovery:
    def __init__(self):
        self.radio = Radio()
        self.cooldown = 0
        self.attempted = False
        self.message = ''
        self.restore_unconfirmed = False
        self.clear()

    def clear(self):
        self.profile = None
        self.phase = None
        self.candidate = None
        self.sample_time = None
        self.deadline = 0
        self.restore_due = False

    @contextmanager
    def session(self, sock):
        try:
            yield
        finally:
            self.finish(sock)

    def finish(self, sock):
        # Once K was attempted, always return to CAT even on cancellation or timeout.
        try:
            if self.restore_due:
                self.restore(sock)
        finally:
            self.radio.close()
            self.restore_unconfirmed = False
            self.clear()

    def restore(self, sock):
        self.restore_due = False
        sock.sendall(b'J')
        self.phase = 'restore'

    def report(self, monitor, message):
        self.message = message
        monitor.record_connection(message)

    def eligible(self, m, now):
        s = m.state
        info = s.get('info') or {}
        stamps = s.get('_field_times', {})
        return (m.allow_hardware and m.settings.get('auto_cat_recovery') is True
                and not any((m.simulate, m.read_only, m.mode_test, m.tune_test, m.power_test,
                             m.readiness_test, m.stop.is_set(), m.controls.pending, m.controls.uncertain))
                and now - m.controls.last_sent >= 2
                and supported(info)
                and s.get('connection') == 'Connected' and s.get('status') in ('Off', 'Standby')
                and s.get('transmitting') is False and not s.get('tune_mode')
                and s.get('autotune_phase') not in ACTIVE_TUNE and s.get('manual_phase') != 'active'
                and not s.get('faults') and not s.get('fault')
                and s.get('input') in (None, 0) and s.get('forward') in (None, 0)
                and valid_band(s.get('frequency_khz'))
                and all(0 <= now - stamps.get(k, -100) <= 3 for k in ('antenna_status','frequency_khz')))

    def tick(self, m, sock, tokens, now):
        # During the temporary NO-CAT interval, restoring the saved profile takes
        # precedence over all other work, even if the user unchecks the option.
        if self.phase == 'temporary':
            if 'NOCAT' in tokens or now >= self.deadline or not self.eligible(m, now):
                self.restore(sock)
                self.deadline = now + 2
            return
        if self.phase == 'restore':
            profile = active_profile(tokens)
            if profile and profile == self.profile:
                self.restore_unconfirmed = False
                self.phase = 'verify'
                self.deadline = now + 7
                sock.sendall(b'F')
                sock.sendall(b'?')
            elif profile is not None or now >= self.deadline:
                self.restore_unconfirmed = True
                self.report(m, 'CAT restore unconfirmed. Check the amplifier before transmitting.')
                self.clear()
            return
        if self.restore_unconfirmed:
            # A matching frequency alone cannot verify that CAT was restored.
            self.radio.close()
            return
        if self.phase and now >= self.deadline:
            self.report(m, 'CAT recovery unconfirmed. Check the radio and amplifier.')
            self.clear()
            return
        if not self.eligible(m, now):
            if self.phase == 'verify':
                return
            self.clear()
            self.radio.close()
            if not m.settings.get('auto_cat_recovery'):
                self.message = ''
            elif not self.attempted:
                self.message = 'Waiting for fresh readings from the idle amplifier.'
            return
        if self.phase == 'profile':
            self.profile = active_profile(tokens)
            if self.profile is None:
                return
            if not self.profile:
                self.report(m, 'CAT recovery skipped. Check the radio profile on the amplifier.')
                self.clear()
                return
            self.phase = 'idle'
            sock.sendall(b'?')
            return
        if self.phase in ('idle', 'final') and active_profile(tokens) is not None:
            self.clear()
            return
        if self.phase == 'idle':
            if any(re.fullmatch(r'ST[0-9AF][01]00-.*', t) for t in tokens):
                self.phase = 'final'
                sock.sendall(b'F')
            return
        if not any(re.fullmatch(r'FR\d+', t) for t in tokens):
            return
        host = m.settings['k4_host']
        khz = m.state['frequency_khz']
        hz = self.radio.read(host)
        if not hz or not valid_band(hz // 1000) or host != m.settings['k4_host'] or not self.eligible(m, time.monotonic()):
            self.clear()
            self.message = 'Waiting for the radio to confirm receive.'
            return
        # OM reports whole kHz. Allow truncation or rounding.
        if abs(hz - khz * 1000) < 1000:
            if self.attempted:
                self.report(m, 'CAT frequencies match again.')
            self.message = 'CAT frequencies match.'
            self.attempted = False
            self.clear()
            return
        if self.phase == 'verify':
            return
        # A changed device or firmware must start a fresh observation window.
        info = m.state['info']
        pair = (host, hz, khz, info['model'], info['firmware'], info.get('serial'))
        if self.phase == 'final':
            with m.lock:
                if (pair != self.candidate or host != m.settings['k4_host']
                        or not self.eligible(m, time.monotonic())):
                    self.clear()
                    return
                self.attempted = True
                self.cooldown = now + 60
                self.phase = 'temporary'
                self.deadline = now + 1
                self.restore_due = True
                sock.sendall(b'K')
            self.report(m, 'Frequency mismatch confirmed. Restoring CAT tracking.')
            return
        if self.attempted or now < self.cooldown:
            if self.attempted:
                self.message = 'CAT still disagrees. Check the radio and amplifier.'
            else:
                self.message = 'CAT mismatch. Waiting for recovery cooldown.'
            self.candidate = None
            return
        if pair != self.candidate or self.sample_time is None or now - self.sample_time > 3:
            self.candidate = pair
            self.since = now
            self.message = 'Checking CAT frequency mismatch…'
        self.sample_time = now
        if now - self.since >= 5:
            if not self.eligible(m, time.monotonic()) or host != m.settings['k4_host']:
                self.clear()
                return
            self.phase = 'profile'
            self.deadline = now + 4
            self.cooldown = now + 60
            sock.sendall(b'J')
