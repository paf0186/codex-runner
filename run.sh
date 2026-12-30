#!/bin/bash
# Run one codex job (model $CODEX_RUNNER_MODEL, default gpt-6.3-astra) in the foreground and classify how it ended, so a
# caller that waits on it (a harness background task) learns the outcome.
#   ~/codex-runner/run.sh NOTES_DIR WORKSPACE [PROMPT_FILE] [TIMEOUT_S]
#   ~/codex-runner/run.sh --resume SESSION NOTES_DIR WORKSPACE PROMPT_FILE [TIMEOUT_S]
#   ~/codex-runner/run.sh --attach PID NOTES_DIR    # wait on a job already running
#   ~/codex-runner/run.sh --usage                   # the plan's use (~/codex-runner/usage.py)
# Each CODEX_RUNNER_* setting also accepts its older name, ASTRA_*.
# CODEX_RUNNER_SANDBOX picks codex's sandbox: danger-full-access (default), which
# a run needs to ssh to VMs, run podman or ltvm, or commit to git (Patch
# Watcher runs this way; confinement is then the prompt's job), or
# workspace-write / read-only for runs that should be fenced.
# CODEX_RUNNER_DAYBREAK=1 adds -c daybreak=true (cyber-permissive access). Daybreak
# refuses the default model, so pair it with CODEX_RUNNER_MODEL=gpt-6.1-sol.
# CODEX_RUNNER_FAST=1 asks for the fast tier (-c service_tier="priority"),
# about twice the speed for more of the plan's use.
# CODEX_RUNNER_SEARCH=1 turns on live web search (-c web_search="live"). The prompt defaults to NOTES_DIR/prompt.md. --resume continues a stopped
# job's session, with its context, given a new prompt; the session id is in
# the status line. Writes NOTES_DIR/codex.N.log and NOTES_DIR/status (one
# line), and prints the status line last. Its tokens= is the total codex
# printed, or for a run that was stopped the last count in its session
# file, or "unknown" (never 0 or empty) when neither exists:
#   DONE      exited 0 with a final message
#   FILTERED  stopped by the provider's content filter
#   AUTH      the login was refused (401): needs `codex login` by a human
#   LIMITED   stopped by the plan's rate limit (~/codex-runner/usage.py --reset)
#   TIMEOUT   killed by the timeout
#   NO_FINAL  exited without a final message
#   FAILED    any other non-zero exit
# run.sh itself exits 0 once it has written the status line. With
# CODEX_RUNNER_EXIT=status its exit status says how the run ended: 0 DONE,
# 10 FAILED, 11 NO_FINAL, 12 FILTERED, 13 AUTH, 14 LIMITED, 124 TIMEOUT.

usage() { ~/codex-runner/usage.py; }

next_log() {
	local n=1
	while [[ -e $notes/codex.$n.log ]]; do n=$((n + 1)); done
	echo "$notes/codex.$n.log"
}

main() {
	local notes ws prompt limit log rc s sid tokens line
	local sandbox=${CODEX_RUNNER_SANDBOX:-${ASTRA_SANDBOX:-danger-full-access}}
	local model=${CODEX_RUNNER_MODEL:-${ASTRA_MODEL:-gpt-6.3-astra}}
	local -a extra=()
	[[ ${CODEX_RUNNER_DAYBREAK:-${ASTRA_DAYBREAK:-0}} == 1 ]] && extra=(-c daybreak=true)
	[[ ${CODEX_RUNNER_SEARCH:-${ASTRA_SEARCH:-0}} == 1 ]] && extra+=(-c 'web_search="live"')
	[[ ${CODEX_RUNNER_FAST:-0} == 1 ]] && extra+=(-c 'service_tier="priority"')
	# V8 in codex's code-mode host aborts (SIGTRAP) under an address-space cap.
	ulimit -v unlimited
	case $1 in
	--usage)
		usage
		return
		;;
	--attach)
		notes=$3
		tail --pid="$2" -f /dev/null
		log=$(ls -t "$notes"/codex*.log | head -1)
		rc=unknown
		;;
	--resume)
		notes=$3 ws=$4 prompt=$5 limit=${6:-21600}
		log=$(next_log)
		: > "$notes/final.md"
		(cd "$ws" && timeout "$limit" codex exec resume "$2" -m "$model" "${extra[@]}" \
			-c model_reasoning_effort=${CODEX_RUNNER_EFFORT:-${ASTRA_EFFORT:-xhigh}} -c sandbox_mode="$sandbox" \
			-c "sandbox_workspace_write.writable_roots=[\"$notes\"]" \
			--skip-git-repo-check -o "$notes/final.md" - < "$prompt") \
			> "$log" 2>&1
		rc=$?
		;;
	*)
		notes=$1 ws=$2 prompt=${3:-$1/prompt.md} limit=${4:-21600}
		log=$(next_log)
		: > "$notes/final.md"
		timeout "$limit" codex exec -m "$model" "${extra[@]}" \
			-c model_reasoning_effort=${CODEX_RUNNER_EFFORT:-${ASTRA_EFFORT:-xhigh}} -s "$sandbox" -C "$ws" \
			--add-dir "$notes" --skip-git-repo-check \
			-o "$notes/final.md" - < "$prompt" > "$log" 2>&1
		rc=$?
		;;
	esac
	tokens=$(grep -a -A1 '^tokens used' "$log" | tail -1 | tr -d ,)
	sid=$(grep -a -m1 '^session id:' "$log" | cut -d' ' -f3)
	# A run that was stopped prints no total: take the last count its
	# session recorded, which leaves out a request cut off in flight.
	[[ $tokens =~ ^[0-9]+$ ]] || tokens=
	[[ -n $tokens || -z $sid ]] ||
		tokens=$(~/codex-runner/runcost.py --tokens "$sid" 2> /dev/null)
	if grep -aq 'flagged for possible cybersecurity risk' "$log"; then
		s=FILTERED
	elif grep -aq '^ERROR: unexpected status 401' "$log"; then
		s=AUTH
	elif grep -aqiE '^error.*(usage limit|rate limit|limit reached)' "$log"; then
		s=LIMITED
	elif [[ $rc == 124 ]]; then
		s=TIMEOUT
	elif [[ ! -s $notes/final.md ]]; then
		s=NO_FINAL
	elif [[ $rc == 0 || $rc == unknown ]]; then
		s=DONE
	else
		s=FAILED
	fi
	line="$s rc=$rc session=${sid:-?} tokens=${tokens:-unknown} usage=[$(usage)]"
	line+=" log=$log final=$(head -c 300 "$notes/final.md" | tr '\n' ' ')"
	echo "$(date -Is) $line" > "$notes/status"
	echo "$line"
	[[ ${CODEX_RUNNER_EXIT:-} == status ]] || return 0
	case $s in
	DONE) return 0 ;;
	FAILED) return 10 ;;
	NO_FINAL) return 11 ;;
	FILTERED) return 12 ;;
	AUTH) return 13 ;;
	LIMITED) return 14 ;;
	TIMEOUT) return 124 ;;
	esac
}

# bash reads a script as it runs it: a running copy reads on from its byte
# offset after main returns. Exit on the same line, and replace this file
# with a new one (write elsewhere, then mv) rather than editing it in place.
main "$@"; exit $?
exit
