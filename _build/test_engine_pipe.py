import json, subprocess, sys, time
exe = r"C:\Users\John Lloyd\Desktop\Throw a seed\throw_a_seed_assistant\_build\engine_dist\throw_seed_engine\throw_seed_engine.exe"
p = subprocess.Popen([exe, "--parent-pid", str(0)],
                     stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                     stderr=subprocess.PIPE, text=True, encoding="utf-8",
                     errors="replace", cwd=r"C:\Users\John Lloyd\Desktop\Throw a seed\throw_a_seed_assistant\_build\engine_dist\throw_seed_engine")
got = []
t0 = time.time()
while time.time() - t0 < 12 and len(got) < 3:
    line = p.stdout.readline()
    if not line:
        break
    got.append(line.strip()[:160])
print("lines:", len(got))
for g in got:
    print("  ", g)
p.stdin.write(json.dumps({"action": "quit"}) + "\n"); p.stdin.flush()
time.sleep(1)
print("exit:", p.poll())
err = p.stderr.read()[:800]
print("stderr:", err)
