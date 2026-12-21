#!/bin/sh
set -eu

cd /app
umask 077
lint_cache="/tmp/kotiki-lint-$(id -u)"
mkdir -p "$lint_cache"
probe_dir=$(mktemp -d "$lint_cache/probe.XXXXXX")
trap 'rm -rf -- "$probe_dir"' EXIT
export XDG_CACHE_HOME="$lint_cache" PYRIGHT_PYTHON_CACHE_DIR="$lint_cache/pyright"
export FORCE_COLOR=1 MYPY_FORCE_COLOR=1

cat > "$probe_dir/ruff_lint_case.py" <<'PY'
import json
PY

cat > "$probe_dir/ruff_format_case.py" <<'PY'
LABEL = 'example'
PY

cat > "$probe_dir/pylint_case.py" <<'PY'
def status() -> int:
    return 1
    return 2
PY

{
    printf '%s\n' 'def categorize(value: int) -> int:'
    for category in 0 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
        printf '    if value == %s:\n        return %s\n' "$category" "$category"
    done
    printf '%s\n' '    return -1'
} > "$probe_dir/flake8_case.py"

cat > "$probe_dir/mypy_case.py" <<'PY'
def identity(value):
    return value
PY

cat > "$probe_dir/pyright_case.py" <<'PY'
from typing import LiteralString


def label(value: LiteralString) -> str:
    return value


def label_from_value(value: str) -> str:
    return label(value)
PY

cat > "$probe_dir/bandit_case.py" <<'PY'
def checked_value(value: int) -> int:
    assert value >= 0  # noqa: S101
    return value
PY

probe_failed=0
probe() {
    tool=$1
    expected_file=$2
    expected_message=$3
    expected_status=$4
    shift 4

    actual_status=0
    output=$("$@" 2>&1) || actual_status=$?
    printf '\n\033[1;36m%s\033[0m\n%s\n' "$tool" "$output"
    if [ "$actual_status" -ne "$expected_status" ] ||
       ! printf '%s\n' "$output" | grep -Fq "$expected_file" ||
       ! printf '%s\n' "$output" | grep -Fq "$expected_message"; then
        printf '\033[31mMissing expected diagnostic: %s in %s\033[0m\n' \
            "$expected_message" "$expected_file" >&2
        probe_failed=1
    fi
    for candidate in "$probe_dir"/*.py; do
        candidate=${candidate##*/}
        if [ "$candidate" != "$expected_file" ] &&
           printf '%s\n' "$output" | grep -Fq "$candidate"; then
            printf '\033[31mUnexpected finding in %s\033[0m\n' "$candidate" >&2
            probe_failed=1
        fi
    done
}

probe 'Ruff lint' ruff_lint_case.py F401 1 \
    ruff check --config /app/pyproject.toml --color always "$probe_dir"/*.py
probe 'Ruff format' ruff_format_case.py 'Would reformat' 1 \
    ruff format --config /app/pyproject.toml --check --color always "$probe_dir"/*.py
probe Pylint pylint_case.py W0101 4 \
    pylint --output-format=colorized --score=no --disable=all \
    --enable=cyclic-import,unreachable,useless-super-delegation "$probe_dir"/*.py
probe Flake8 flake8_case.py C901 1 \
    flake8 --color=always --select=C901 --max-complexity=15 "$probe_dir"/*.py
probe mypy mypy_case.py no-untyped-def 1 \
    mypy --config-file /app/pyproject.toml "$probe_dir"/*.py
probe Pyright pyright_case.py reportArgumentType 1 \
    pyright --project /app --pythonpath "$(command -v python)" "$probe_dir"/*.py
probe Bandit bandit_case.py B101 1 \
    bandit -q -r "$probe_dir"

if [ "$probe_failed" -eq 0 ]; then
    printf '\n\033[32mEvery checker found its expected case.\033[0m\n'
fi
exit "$probe_failed"
