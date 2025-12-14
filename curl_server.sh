mkdir -p /tmp/mptcp_web && cd /tmp/mptcp_web
dd if=/dev/urandom of=200K.dat bs=1K count=200
dd if=/dev/urandom of=2M.dat bs=1M count=2
python3 -m http.server 8000
