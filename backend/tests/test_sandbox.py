"""Real sandbox tests: require Docker + images (gcc:14, python:3.13-slim, eclipse-temurin:21-jdk)."""
import shutil
import subprocess

import pytest

from app.services.execution import DockerBackend

pytestmark = pytest.mark.docker


def _have(*imgs):
    if not shutil.which("docker"):
        return False
    out = subprocess.run(["docker", "images", "--format", "{{.Repository}}:{{.Tag}}"], capture_output=True, text=True)
    return all(i in out.stdout for i in imgs)


need = lambda *i: pytest.mark.skipif(not _have(*i), reason=f"missing docker images {i}")  # noqa: E731
be = DockerBackend()

C_SUM = '#include <stdio.h>\nint main(){int a,b;scanf("%d %d",&a,&b);printf("%d\\n",a+b);return 0;}'


@need("gcc:14")
def test_c_compile_and_run_multiple_cases():
    r = be.run("c", C_SUM, ["1 2\n", "10 20\n"])
    assert r.compile_ok and [c.stdout.strip() for c in r.cases] == ["3", "30"] and all(c.verdict == "ok" for c in r.cases)


@need("gcc:14")
def test_c_compile_error_reported():
    r = be.run("c", "int main(){ return x; }", ["\n"])
    assert not r.compile_ok and "error" in r.compile_output


@need("gcc:14")
def test_cpp_runs():
    r = be.run("cpp", '#include <iostream>\nint main(){int a,b;std::cin>>a>>b;std::cout<<a*b<<"\\n";}', ["6 7\n"])
    assert r.compile_ok and r.cases[0].stdout.strip() == "42"


@need("python:3.13-slim")
def test_python_runs_and_runtime_error():
    r = be.run("python", "print(int(input())*2)", ["21\n"])
    assert r.cases[0].stdout.strip() == "42"
    r = be.run("python", "raise SystemExit(3)", ["\n"])
    assert r.cases[0].verdict == "runtime_error" and r.cases[0].exit_code == 3


@need("eclipse-temurin:21-jdk")
def test_java_runs():
    src = 'import java.util.*;public class Main{public static void main(String[] a){Scanner s=new Scanner(System.in);System.out.println(s.nextInt()+1);}}'
    r = be.run("java", src, ["41\n"])
    assert r.compile_ok and r.cases[0].stdout.strip() == "42"


@need("python:3.13-slim")
def test_infinite_loop_is_killed_by_time_limit():
    r = be.run("python", "while True: pass", ["\n"])
    assert r.cases[0].verdict == "time_or_memory_limit"


@need("python:3.13-slim")
def test_memory_bomb_is_contained():
    r = be.run("python", "x=bytearray(2*1024**3)\nprint(len(x))", ["\n"])
    assert r.cases[0].verdict != "ok"


@need("python:3.13-slim")
def test_fork_bomb_is_contained_and_host_survives():
    r = be.run("python", "import os\nwhile True:\n    os.fork()", ["\n"])
    assert r.cases[0].verdict in ("time_or_memory_limit", "runtime_error")
    assert subprocess.run(["docker", "ps", "-q", "--filter", "name=orqo-run-"], capture_output=True, text=True).stdout.strip() == ""


@need("python:3.13-slim")
def test_no_network():
    src = "import socket\ns=socket.socket();s.settimeout(3)\ntry:\n    s.connect(('1.1.1.1',53));print('NET')\nexcept Exception as e:\n    print('blocked')"
    assert be.run("python", src, ["\n"]).cases[0].stdout.strip() == "blocked"


@need("python:3.13-slim")
def test_filesystem_is_readonly_and_no_host_secrets():
    src = ("import os\n"
           "for p in ['/etc/orqo_probe','/usr/orqo_probe']:\n"
           "    try:\n        open(p,'w').write('x'); print('WROTE',p)\n    except Exception: print('ro',p)\n"
           "print(os.path.exists('/var/run/docker.sock'), os.path.exists('/home'), os.environ.get('JWT_SECRET'), os.environ.get('DATABASE_URL'))\n"
           "print(os.getuid())")
    out = be.run("python", src, ["\n"]).cases[0].stdout
    assert "WROTE" not in out and "False" in out and "None None" in out and out.strip().endswith("65534")


@need("python:3.13-slim")
def test_output_flood_is_capped():
    r = be.run("python", "import sys\nwhile True: sys.stdout.write('A'*65536)", ["\n"])
    assert len(r.cases[0].stdout) <= 70_000 and r.cases[0].verdict != "ok"


@need("python:3.13-slim")
def test_containers_are_cleaned_up():
    be.run("python", "print(1)", ["\n"])
    assert subprocess.run(["docker", "ps", "-aq", "--filter", "name=orqo-run-"], capture_output=True, text=True).stdout.strip() == ""
