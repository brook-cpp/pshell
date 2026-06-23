# pshell

`pshell` is a small Linux command line tool for running the same shell command on
many servers over SSH.

It supports:

- host list from command line or file
- SSH key login: `user + passwordless key`
- password login: `user + password`, via `sshpass`
- configurable parallelism
- separated terminal output for each host

## Usage

```bash
./pshell.py -h "10.0.0.11,10.0.0.12" -u root -j 5 'hostname && uptime'
```

Use a host file:

```bash
./pshell.py -f hosts.txt -u deploy -j 20 'systemctl status nginx --no-pager'
```

Password login:

```bash
./pshell.py -h "10.0.0.11,10.0.0.12" -u root -p 'your-password' 'id'
```

Password mode requires `sshpass`:

```bash
sudo apt-get install sshpass
```

All hosts use the same user, password, and SSH port. If you need a non-default
SSH port, pass `--port`.

## Host File Format

`hosts.txt` can contain one host per line or comma-separated hosts. Blank lines
and comments are ignored.

```text
# production
10.0.0.11
10.0.0.12,10.0.0.13
web02
```

## Output Format

Each host is printed as a separate block:

```text
===== root@10.0.0.11 | OK | exit=0 =====
[stdout]
web01
===== end root@10.0.0.11 =====
```

If any host fails, `pshell` exits with code `1`. Argument errors exit with code
`2`.

## Notes

By default, `pshell` disables strict host key checking so first-time connections
do not block a large batch run. Use `--strict-host-key-checking` to keep OpenSSH's
normal host key verification behavior.
