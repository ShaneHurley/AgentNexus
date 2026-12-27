# Shared by both hooks and tools/publish.sh. Edit these lists to change what may never be published.
DENY='(^|/)(\.simpleide|\.daily-coder|\.agentnexus|\.mark3|myVoice|shane-voice[^/]*|user_data)/|\.(sqlite3?|db)(-wal|-shm|-journal)?"?$|(^|/)(\.env|secrets\.json)"?$|\.(pem|key|token)"?$'
KEYS='sk-or-v1-[0-9a-f]{64}|sk-ant-[a-z0-9]+-[A-Za-z0-9_-]{80,}|sk-proj-[A-Za-z0-9_-]{60,}|gh[pousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{60,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{35}'
FAKE='EXAMPLE|1234567890|1111111111|2222222222|0000000000'

# Reads file names. Prints the ones that must stay private.
private_paths() { LC_ALL=C grep -E "$DENY" | sort -u; }
# Reads a diff. Prints a shortened form of any real-looking key on an added line.
leaked_keys() { LC_ALL=C grep -a '^+' | LC_ALL=C grep -aoE "$KEYS" | LC_ALL=C grep -avE "$FAKE" | cut -c1-12 | sort -u; }
