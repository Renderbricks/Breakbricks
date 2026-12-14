import os
import subprocess
import sys

TEST = ("import time; t = time.perf_counter(); import rapier3d as R; d = time.perf_counter() - t\n"
        "w = R.PhysicsWorld(gravity=(0, 0, -9.81)); h = w.add_body(R.RigidBody.dynamic(), [R.Collider.ball(1.0)]); w.step()\n"
        "assert w.rigid_bodies[h].translation.z < 0\n"
        "print('RAPIER_OK', WHERE, 'import', round(d, 3), 's', R.__file__)")
exec(TEST, {"WHERE": "blender"})
import rapier3d

env = dict(os.environ, PYTHONPATH=os.path.dirname(os.path.dirname(rapier3d.__file__)))
exe = sys.executable
print("sys.executable", exe)
r = subprocess.run([exe, "-c", "WHERE = 'child'\n" + TEST], env=env, capture_output=True, text=True,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
print(r.stdout, r.stderr, r.returncode)
