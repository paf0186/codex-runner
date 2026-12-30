#!/usr/bin/python3
"""Token use of codex sessions, from their rollout files: model, turns,
uncached and cached input, output, and the share of turns spent polling
(tail, wc, sleep, empty write_stdin).  Usage: runcost.py SESSION_ID...
or runcost.py NOTES_DIR... (reads the session id from NOTES_DIR/status).
runcost.py --tokens SESSION_ID prints one number, the figure codex exec
prints as "tokens used" (input not served from cache, plus output), from
the last count the session recorded; it prints nothing and exits 1 when
the session recorded none.  run.sh uses it for a run that was stopped.

Measured 2026-09-26/27 from windows where only one model ran: the weekly
plan meter moved about 0.28% per million cached input tokens on
gpt-6-astra and about 0.043% on gpt-6-sol; cached input is nearly all of
the volume. gpt-6.1-sol, the model now in use: at most 0.057% per million cached
input tokens (2026-09-30: three runs, 88M cached, 5% of a fresh week;
another session's job shared the meter, so an upper bound)."""
import glob
import json
import os
import re
import sys

PCT_PER_M = {'gpt-6-astra': 0.28, 'gpt-6-sol': 0.043, 'gpt-6.1-sol': 0.057}


def session_file(arg):
	if os.path.isdir(arg):
		m = None
		for line in open(os.path.join(arg, 'status')):
			m = re.search(r'session=(\S+)', line) or m
		if not m:
			return None
		arg = m.group(1)
	hits = glob.glob(os.path.expanduser('~/.codex/sessions/*/*/*/*%s*.jsonl' % arg))
	return hits[0] if hits else None


def cost(path):
	model = None
	usage = None
	calls = polls = 0
	for line in open(path, errors='replace'):
		try:
			j = json.loads(line)
		except ValueError:
			continue
		p = j.get('payload') or {}
		if model is None and isinstance(p, dict) and p.get('model'):
			model = p['model']
		if p.get('type') == 'token_count' and (p.get('info') or {}).get('total_token_usage'):
			usage = p['info']['total_token_usage']
		if p.get('type') in ('function_call', 'custom_tool_call', 'local_shell_call'):
			calls += 1
			a = str(p.get('arguments') or p.get('input') or p.get('action') or '')
			if re.search(r'\btail\b|wc -l|\bsleep\b|write_stdin', a):
				polls += 1
	if model is None:
		m = re.search(r'"model":"([^"]+)"', open(path, errors='replace').read(200000))
		model = m.group(1) if m else '?'
	return model, usage, calls, polls


def tokens_used(arg):
	path = session_file(arg)
	u = cost(path)[1] if path else None
	if not u or 'input_tokens' not in u:
		return None
	return (u['input_tokens'] - u.get('cached_input_tokens', 0)
		+ u.get('output_tokens', 0))


def main():
	if sys.argv[1:2] == ['--tokens']:
		n = tokens_used(sys.argv[2]) if len(sys.argv) == 3 else None
		if n is None:
			sys.exit(1)
		print(n)
		return
	for arg in sys.argv[1:]:
		path = session_file(arg)
		name = os.path.basename(os.path.normpath(arg))
		if not path:
			print('%s: no session file found' % name)
			continue
		model, u, calls, polls = cost(path)
		u = u or {}
		cached = u.get('cached_input_tokens', 0)
		line = '%s %s: %d tool calls (%d polling), input %.1fM (%.1fM cached), output %.0fk' % (
			name, model, calls, polls, u.get('input_tokens', 0) / 1e6, cached / 1e6,
			u.get('output_tokens', 0) / 1e3)
		if model in PCT_PER_M:
			line += ', about %.1f%% of the week' % (cached / 1e6 * PCT_PER_M[model])
		print(line)


if __name__ == '__main__':
	main()
