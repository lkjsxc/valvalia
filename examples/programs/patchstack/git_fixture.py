"""Git operates on private fixture trees only, without inherited config or drivers."""
import os
import subprocess


def git(root, *args, status=0, data=b""):
    env = {"PATH": os.environ["PATH"], "LC_ALL": "C", "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_ATTR_NOSYSTEM": "1",
           "GIT_CEILING_DIRECTORIES": str(root.parent)}
    result = subprocess.run(["git", *args], cwd=root, env=env, input=data,
                            capture_output=True, timeout=10)
    assert result.returncode == status, (args, result.returncode, result.stderr)
    return result.stdout
