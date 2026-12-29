#!/usr/bin/env python3
"""Codex plan usage, from the CLI's app server (account/rateLimits/read and
account/usage/read): each rate-limit window's use and reset time, unused
reset credits, and tokens today and over the last seven days.

    ~/codex-runner/usage.py          # one line
    ~/codex-runner/usage.py --reset  # spend a reset credit, only if a limit is reached
"""
import datetime
import json
import subprocess
import sys
import time
import uuid


def call(*reqs):
    """Send requests (method, params) to a fresh app server; their results in order."""
    p = subprocess.Popen(['codex', 'app-server'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, text=True)
    msgs = [{"id": 0, "method": "initialize", "params": {"clientInfo": {"name": "codex-runner-usage", "version": "1"}}},
            {"method": "initialized"}]
    ids = list(range(1, len(reqs) + 1))
    msgs += [{"id": i, "method": m, **({"params": pa} if pa is not None else {})} for i, (m, pa) in zip(ids, reqs)]
    for m in msgs:
        p.stdin.write(json.dumps(m) + '\n')
    p.stdin.flush()
    got, t0 = {}, time.time()
    try:
        while not set(ids) <= got.keys() and time.time() - t0 < 30:
            line = p.stdout.readline()
            if not line:
                break
            m = json.loads(line)
            if m.get('id') in ids:
                got[m['id']] = m.get('result', m.get('error'))
    finally:
        p.kill()
    return [got.get(i) for i in ids]


def reset():
    limits, = call(('account/rateLimits/read', None))
    r = limits['rateLimits']
    full = r.get('rateLimitReachedType') or any(
        (r.get(k) or {}).get('usedPercent', 0) >= 100 for k in ('primary', 'secondary'))
    if not full:
        print('no limit reached; not spending a reset credit')
        return 1
    res, = call(('account/rateLimitResetCredit/consume', {'idempotencyKey': str(uuid.uuid4())}))
    print('reset:', json.dumps(res))
    return 0 if (res or {}).get('outcome') == 'reset' else 1


def busy():
    """Running codex jobs.  Only matters when the login token is about to
    expire (see token_hours_left): then two processes may both refresh it."""
    import glob
    jobs = []
    for f in glob.glob('/proc/[0-9]*/cmdline'):
        try:
            argv = open(f, 'rb').read().split(b'\0')
        except OSError:
            continue
        node_job = len(argv) > 2 and argv[0].endswith(b'node') and argv[1].endswith(b'/codex') and argv[2] == b'exec'
        # the CLI wrapper now execs the native binary directly
        native_job = len(argv) > 1 and argv[0].endswith(b'/codex') and argv[1] == b'exec'
        if node_job or native_job:
            jobs.append(f.split('/')[2])
    return jobs


def token_hours_left():
    """Hours until the login's access token expires, None if unreadable."""
    import base64, os, time
    try:
        tok = json.load(open(os.path.expanduser('~/.codex/auth.json')))['tokens']['access_token']
        body = tok.split('.')[1]
        exp = json.loads(base64.urlsafe_b64decode(body + '=' * (-len(body) % 4)))['exp']
    except (OSError, KeyError, IndexError, ValueError, TypeError):
        return None
    return (exp - time.time()) / 3600


# A query with jobs running was checked on 2026-12-21 (three jobs, a token
# with six days left): the login file was untouched and the jobs ran on.
# The app server has no reason to refresh a token that is not near expiry.
REFRESH_MARGIN_H = 48


def main():
    left = token_hours_left()
    if busy() and (left is None or left < REFRESH_MARGIN_H) and '--force' not in sys.argv:
        print('a codex job is running and the login token %s; not querying (--force to query anyway)'
              % ('is unreadable' if left is None else 'expires in %.0f h' % left))
        return 2
    if sys.argv[1:2] == ['--reset']:
        return reset()
    limits, usage = call(('account/rateLimits/read', None), ('account/usage/read', None))
    if not limits:
        print('no answer from codex app-server')
        return 1
    if 'rateLimits' not in limits:
        print('codex app-server error: %s' % limits.get('message', limits)[:300])
        return 1
    out = []
    r = limits['rateLimits']
    for k in ('primary', 'secondary'):
        w = r.get(k)
        if w:
            mins = w['windowDurationMins']
            name = 'weekly' if mins == 10080 else '%gh' % (mins / 60) if mins < 1440 else '%gd' % (mins / 1440)
            out.append('%s %d%% used, resets %s' % (name, w['usedPercent'],
                       time.strftime('%a %b %d %H:%M', time.localtime(w['resetsAt']))))
    if r.get('rateLimitReachedType'):
        out.append('LIMIT REACHED: %s' % r['rateLimitReachedType'])
    credits = [c for c in (limits.get('rateLimitResetCredits') or {}).get('credits', []) if c['status'] == 'available']
    if credits:
        out.append('%d reset credit%s unused' % (len(credits), '' if len(credits) == 1 else 's'))
    if usage:
        days = {b['startDate']: b['tokens'] for b in usage.get('dailyUsageBuckets', [])}
        today = datetime.date.today()
        week = sum(days.get(str(today - datetime.timedelta(d)), 0) for d in range(7))
        out.append('tokens today %.1fM, last 7 days %.1fM' % (days.get(str(today), 0) / 1e6, week / 1e6))
    print('; '.join(out))
    return 0


if __name__ == '__main__':
    sys.exit(main())
