"""Untrusted-code execution backends. These run ONLY inside the execution worker, never in the API process.

DockerBackend: one throw-away container per submission (compile once, run each test case via `docker exec`).
Hidden test inputs reach the program only through stdin; expected outputs never enter the container.
It requires access to a Docker daemon, which is root-equivalent on that host: run the worker on a dedicated
machine/VM, never co-located with the database or API. This is defence-in-depth, NOT a proof of safety.

Judge0Backend: adapter for a self-hosted Judge0 CE (>= 1.13.1). Not exercised in this repo's tests (no Judge0
instance available); verify against your deployment before relying on it.
"""
import base64
import subprocess
import time
import uuid
from dataclasses import dataclass, field

import httpx

from ..config import get_settings

LANGUAGES = {
    "c": {"image": "gcc:14", "file": "main.c", "compile": "gcc -O2 -std=c17 -o /work/a.out /work/main.c -lm",
          "run": "/work/a.out", "mem": 256},
    "cpp": {"image": "gcc:14", "file": "main.cpp", "compile": "g++ -O2 -std=c++20 -o /work/a.out /work/main.cpp",
            "run": "/work/a.out", "mem": 256},
    "python": {"image": "python:3.13-slim", "file": "main.py", "compile": None,
               "run": "python3 -I /work/main.py", "mem": 256},
    "java": {"image": "eclipse-temurin:21-jdk", "file": "Main.java", "compile": "javac -d /work /work/Main.java",
             "run": "java -Xmx256m -Xss16m -XX:+UseSerialGC -cp /work Main", "mem": 640},
}


@dataclass
class CaseOutcome:
    verdict: str            # ok | time_or_memory_limit | runtime_error | output_limit
    stdout: str = ""
    stderr: str = ""
    exit_code: int | None = None
    time_ms: int = 0


@dataclass
class ExecResult:
    compile_ok: bool
    compile_output: str = ""
    cases: list[CaseOutcome] = field(default_factory=list)
    infra_error: str | None = None


class ExecutionUnavailable(Exception):
    pass


def normalize(s: str) -> str:
    return "\n".join(line.rstrip() for line in s.replace("\r\n", "\n").rstrip("\n").split("\n")).rstrip()


def _force_remove(name: str) -> None:
    """A fork-bombed container can make `docker rm -f` slow; escalate kill -> rm and retry."""
    for _ in range(3):
        try:
            if _docker("rm", "-f", name, timeout=60).returncode == 0:
                return
        except subprocess.TimeoutExpired:
            pass
        try:
            _docker("kill", name, timeout=20)
        except subprocess.TimeoutExpired:
            pass


def reap_orphans() -> int:
    """Remove leftover sandbox containers (worker crash, wedged teardown). Safe to call periodically."""
    try:
        ids = _docker("ps", "-aq", "--filter", "name=orqo-run-", "--filter", "status=exited", timeout=20).stdout.decode().split()
        if ids:
            _docker("rm", "-f", *ids, timeout=60)
        return len(ids)
    except Exception:
        return 0


def _docker(*args: str, input: bytes | None = None, timeout: float = 60):
    return subprocess.run(["docker", *args], input=input, capture_output=True, timeout=timeout)


class DockerBackend:
    def run(self, language: str, source: str, stdins: list[str]) -> ExecResult:
        s = get_settings()
        spec = LANGUAGES.get(language)
        if not spec:
            raise ValueError("unsupported language")
        name = f"orqo-run-{uuid.uuid4().hex[:16]}"
        mem = spec["mem"]
        try:
            r = _docker("run", "-d", "--name", name, "--network", "none", "--memory", f"{mem}m",
                        "--memory-swap", f"{mem}m", "--pids-limit", "128", "--cpus", "1", "--read-only",
                        "--tmpfs", "/work:rw,exec,nosuid,size=64m,mode=1777",
                        "--tmpfs", "/tmp:rw,noexec,nosuid,size=16m", "--cap-drop", "ALL",
                        "--security-opt", "no-new-privileges", "--user", "65534:65534", "-w", "/work",
                        "-e", "HOME=/work", spec["image"], "sleep", "300", timeout=60)
        except (FileNotFoundError, subprocess.TimeoutExpired) as e:
            raise ExecutionUnavailable(f"docker unavailable: {e}")
        if r.returncode != 0:
            raise ExecutionUnavailable(r.stderr.decode(errors="replace")[:300])
        try:
            w = _docker("exec", "-i", name, "sh", "-c", f"cat > /work/{spec['file']}", input=source.encode())
            if w.returncode != 0:
                raise ExecutionUnavailable("could not write source")
            compile_output = ""
            if spec["compile"]:
                c = _docker("exec", name, "sh", "-c",
                            f"timeout -s KILL 25 {spec['compile']} 2>&1 | head -c 8192; exit $(true)", timeout=40)
                compile_output = c.stdout.decode(errors="replace")
                chk = _docker("exec", name, "sh", "-c",
                              "[ -f /work/a.out ] || ls /work/*.class >/dev/null 2>&1", timeout=10)
                if chk.returncode != 0:
                    return ExecResult(False, compile_output)
            res = ExecResult(True, compile_output)
            lim = s.exec_max_output_bytes
            wedged = False
            t = int(s.exec_time_limit_s)
            for stdin in stdins:
                script = (f"ulimit -f 2048; rm -f /work/o /work/e; "
                          f"timeout -s KILL {t} {spec['run']} >/work/o 2>/work/e; code=$?; "
                          f"echo $code; head -c {lim} /work/o; head -c 4096 /work/e >&2")
                t0 = time.monotonic()
                try:
                    p = _docker("exec", "-i", name, "sh", "-c", script, input=stdin.encode(), timeout=t + 15)
                except subprocess.TimeoutExpired:
                    # container is wedged (fork bomb / unkillable): abandon it; `rm -f` in `finally` reaps it.
                    ms = int((time.monotonic() - t0) * 1000)
                    res.cases.append(CaseOutcome("time_or_memory_limit", time_ms=ms))
                    wedged = True
                    break
                ms = int((time.monotonic() - t0) * 1000)
                out = p.stdout.decode(errors="replace")
                first, _, rest = out.partition("\n")
                try:
                    code = int(first.strip())
                except ValueError:
                    code = -1
                if code in (137, 124):
                    v = "time_or_memory_limit"
                elif code == 153:
                    v = "output_limit"
                elif code != 0:
                    v = "runtime_error"
                else:
                    v = "ok"
                res.cases.append(CaseOutcome(v, rest, p.stderr.decode(errors="replace"), code, ms))
            if wedged:
                res.cases.extend(CaseOutcome("time_or_memory_limit") for _ in stdins[len(res.cases):])
            return res
        finally:
            _force_remove(name)


JUDGE0_IDS = {"c": 50, "cpp": 54, "python": 71, "java": 62}


class Judge0Backend:
    def __init__(self):
        s = get_settings()
        if not s.judge0_url:
            raise ExecutionUnavailable("JUDGE0_URL not configured")
        self.url = s.judge0_url.rstrip("/")
        self.headers = {"X-Auth-Token": s.judge0_auth_token} if s.judge0_auth_token else {}

    def run(self, language: str, source: str, stdins: list[str]) -> ExecResult:
        s = get_settings()
        res = ExecResult(True)
        b64 = lambda x: base64.b64encode(x.encode()).decode()  # noqa: E731
        with httpx.Client(timeout=30, headers=self.headers) as c:
            for stdin in stdins:
                try:
                    r = c.post(f"{self.url}/submissions?base64_encoded=true&wait=false", json={
                        "language_id": JUDGE0_IDS[language], "source_code": b64(source), "stdin": b64(stdin),
                        "cpu_time_limit": s.exec_time_limit_s, "memory_limit": s.exec_memory_mb * 1024,
                        "enable_network": False})
                    r.raise_for_status()
                    token = r.json()["token"]
                    for _ in range(100):
                        g = c.get(f"{self.url}/submissions/{token}?base64_encoded=true")
                        g.raise_for_status()
                        d = g.json()
                        if d["status"]["id"] > 2:
                            break
                        time.sleep(0.3)
                except (httpx.HTTPError, KeyError) as e:
                    raise ExecutionUnavailable(str(e))
                dec = lambda k: base64.b64decode(d[k]).decode(errors="replace") if d.get(k) else ""  # noqa: E731
                sid = d["status"]["id"]
                if sid == 6:
                    return ExecResult(False, dec("compile_output"))
                v = {3: "ok", 5: "time_or_memory_limit"}.get(sid, "runtime_error")
                res.cases.append(CaseOutcome(v, dec("stdout"), dec("stderr"), d.get("exit_code")))
        return res


def get_backend():
    s = get_settings()
    return Judge0Backend() if s.exec_backend == "judge0" else DockerBackend()
