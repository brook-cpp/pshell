#!/usr/bin/env python3
"""Run a command on many Linux hosts over SSH."""

from __future__ import annotations

import argparse
import concurrent.futures
import dataclasses
import os
import shutil
import subprocess
import sys
from typing import Iterable, Sequence


DEFAULT_CONNECT_TIMEOUT = 10


@dataclasses.dataclass(frozen=True)
class Target:
    host: str
    user: str
    port: int

    @property
    def label(self) -> str:
        if self.port == 22:
            return f"{self.user}@{self.host}"
        return f"{self.user}@{self.host}:{self.port}"


@dataclasses.dataclass(frozen=True)
class HostResult:
    target: Target
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0


def split_hosts(value: str | None) -> list[str]:
    if not value:
        return []
    hosts: list[str] = []
    for item in value.replace("\n", ",").split(","):
        item = item.strip()
        if item and not item.startswith("#"):
            hosts.append(item)
    return hosts


def read_host_file(path: str | None) -> list[str]:
    if not path:
        return []
    hosts: list[str] = []
    with open(path, "r", encoding="utf-8") as host_file:
        for raw_line in host_file:
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            hosts.extend(split_hosts(line))
    return hosts


def unique_preserving_order(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        result.append(item)
    return result


def parse_target(raw: str, user: str, port: int) -> Target:
    host = raw.strip()
    if "@" in host:
        raise ValueError(f"invalid host {raw!r}: pass the shared user with -u/--user")
    if ":" in host and not (host.startswith("[") and host.endswith("]")):
        raise ValueError(f"invalid host {raw!r}: pass the shared port with --port")
    host = host.strip("[]")
    if not host:
        raise ValueError(f"invalid host {raw!r}: empty host")
    if not user:
        raise ValueError("missing user; pass -u/--user")
    if port <= 0 or port > 65535:
        raise ValueError("--port must be 1-65535")
    return Target(host=host, user=user, port=port)


def build_ssh_command(
    target: Target,
    remote_command: str,
    *,
    password: str | None,
    connect_timeout: int,
    strict_host_key_checking: bool,
) -> list[str]:
    command: list[str] = []
    if password is not None:
        command.extend(["sshpass", "-e"])

    command.extend(
        [
            "ssh",
            "-p",
            str(target.port),
            "-o",
            f"ConnectTimeout={connect_timeout}",
            "-o",
            "BatchMode=no" if password is not None else "BatchMode=yes",
        ]
    )
    if not strict_host_key_checking:
        command.extend(
            [
                "-o",
                "StrictHostKeyChecking=no",
                "-o",
                "UserKnownHostsFile=/dev/null",
            ]
        )
    command.extend([f"{target.user}@{target.host}", remote_command])
    return command


def run_on_host(
    target: Target,
    remote_command: str,
    *,
    password: str | None,
    connect_timeout: int,
    strict_host_key_checking: bool,
) -> HostResult:
    command = build_ssh_command(
        target,
        remote_command,
        password=password,
        connect_timeout=connect_timeout,
        strict_host_key_checking=strict_host_key_checking,
    )
    env = os.environ.copy()
    if password is not None:
        env["SSHPASS"] = password
    completed = subprocess.run(
        command,
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    return HostResult(
        target=target,
        returncode=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
    )


def print_result(result: HostResult) -> None:
    status = "OK" if result.ok else "FAILED"
    print(f"===== {result.target.label} | {status} | exit={result.returncode} =====")
    if result.stdout:
        print("[stdout]")
        print(result.stdout, end="" if result.stdout.endswith("\n") else "\n")
    if result.stderr:
        print("[stderr]", file=sys.stderr)
        print(result.stderr, end="" if result.stderr.endswith("\n") else "\n", file=sys.stderr)
    if not result.stdout and not result.stderr:
        print("(no output)")
    print(f"===== end {result.target.label} =====")
    sys.stdout.flush()
    sys.stderr.flush()


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="pshell",
        add_help=False,
        description="Batch SSH command runner with per-host terminal output.",
    )
    parser.add_argument("--help", action="help", help="Show this help message and exit.")
    host_group = parser.add_mutually_exclusive_group(required=True)
    host_group.add_argument(
        "-h",
        "--hosts",
        help="Comma-separated hosts, such as '10.0.0.1,web01,web02'.",
    )
    host_group.add_argument(
        "-f",
        "--host-file",
        help="Host list file. Blank lines and lines starting with # are ignored.",
    )
    parser.add_argument("-u", "--user", required=True, help="SSH user for every host.")
    parser.add_argument(
        "-p",
        "--password",
        help="SSH password for every host. Requires sshpass on the machine running pshell.",
    )
    parser.add_argument(
        "-P",
        "--port",
        type=int,
        default=22,
        help="SSH port for every host.",
    )
    parser.add_argument(
        "-j",
        "--parallel",
        type=int,
        default=10,
        help="Maximum number of hosts to run at the same time.",
    )
    parser.add_argument(
        "--connect-timeout",
        type=int,
        default=DEFAULT_CONNECT_TIMEOUT,
        help=f"SSH connection timeout in seconds. Default: {DEFAULT_CONNECT_TIMEOUT}.",
    )
    parser.add_argument(
        "--strict-host-key-checking",
        action="store_true",
        help="Keep OpenSSH host key checking enabled.",
    )
    parser.add_argument(
        "command",
        nargs=argparse.REMAINDER,
        help="Remote command to execute. Use -- before commands that start with '-'.",
    )
    args = parser.parse_args(argv)

    if not args.command:
        parser.error("missing remote command")
    if args.command and args.command[0] == "--":
        args.command = args.command[1:]
    if not args.command:
        parser.error("missing remote command")
    if args.parallel < 1:
        parser.error("--parallel must be >= 1")
    if args.connect_timeout < 1:
        parser.error("--connect-timeout must be >= 1")
    if args.password is not None and shutil.which("sshpass") is None:
        parser.error("password login requires sshpass; install it or use key login")
    if shutil.which("ssh") is None:
        parser.error("ssh command not found")
    return args


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    raw_hosts = unique_preserving_order(
        [*split_hosts(args.hosts), *read_host_file(args.host_file)]
    )
    if not raw_hosts:
        print("pshell: no hosts provided", file=sys.stderr)
        return 2

    try:
        targets = [parse_target(host, args.user, args.port) for host in raw_hosts]
    except ValueError as exc:
        print(f"pshell: {exc}", file=sys.stderr)
        return 2

    remote_command = " ".join(args.command)
    print(f"pshell: running on {len(targets)} host(s), parallel={args.parallel}")

    failures = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.parallel) as executor:
        future_to_target = {
            executor.submit(
                run_on_host,
                target,
                remote_command,
                password=args.password,
                connect_timeout=args.connect_timeout,
                strict_host_key_checking=args.strict_host_key_checking,
            ): target
            for target in targets
        }
        for future in concurrent.futures.as_completed(future_to_target):
            target = future_to_target[future]
            try:
                result = future.result()
            except OSError as exc:
                result = HostResult(target, 255, "", str(exc))
            if not result.ok:
                failures += 1
            print_result(result)

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
