# 이 PC의 SSH 공개키를 라즈베리파이(timesleep@172.30.1.92)의 authorized_keys에 추가한다.
# 실행하면 파이 비밀번호를 한 번 묻는다.
$pub = Get-Content "$env:USERPROFILE\.ssh\id_ed25519.pub" -Raw
$pub | ssh timesleep@172.30.1.92 "mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys && echo KEY-ADDED"
