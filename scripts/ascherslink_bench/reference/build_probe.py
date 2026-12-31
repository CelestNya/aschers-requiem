import os, sys, subprocess, zipfile, shutil, glob

JDK = r"C:\Program Files\Microsoft\jdk-21.0.13.103-hotspot"
HERE = os.path.dirname(os.path.abspath(__file__))
MC_LIBS = r"D:\Projects\aschers-requiem\mc-libs"
GH = r"C:\Users\CelestNya\WorkBuddy\系统空间\mc_opt\build-cache\gradle-home\caches\modules-2\files-2.1"
forge = glob.glob(os.path.join(GH, "net.minecraftforge", "forge", "1.7.10*", "**", "*universal.jar"), recursive=True)[0]
al_jar = r"D:\Projects\aschers-requiem\keel-fork\platform\legacy\versions\1.7.10-forge\build\libs\ascherslink-0.1.0+1.7.10-forge.jar"

cp = ";".join([
    os.path.join(MC_LIBS, "mc-1.7.10-srg.jar"),
    forge,
    os.path.join(MC_LIBS, "guava-17.0.jar"),
    os.path.join(MC_LIBS, "lwjgl-2.9.1.jar"),
    os.path.join(MC_LIBS, "authlib-1.5.21.jar"),
    al_jar,
    r"D:\Program\PCL2\.minecraft\libraries\io\netty\netty-all\4.0.10.Final\netty-all-4.0.10.Final.jar",
    r"C:\Users\CelestNya\WorkBuddy\系统空间\mc_opt\build-cache\gradle-home\caches\modules-2\files-2.1\org.ow2.asm\asm-all\5.0.3\4333508b8dd8ee72aa4e39afa713b3a74579b773\asm-all-5.0.3.jar",
    r"D:\Program\PCL2\.minecraft\libraries\net\minecraft\launchwrapper\1.12\launchwrapper-1.12.jar",
])
src = os.path.join(HERE, "AlGuiProbe.java")
src2 = os.path.join(HERE, "TimerPlugin.java")
src3 = os.path.join(HERE, "AlPingTracker.java")
src4 = os.path.join(HERE, "AlPingTransformer.java")
out = os.path.join(HERE, "probe_build")
if os.path.exists(out):
    shutil.rmtree(out)
os.makedirs(out)
r = subprocess.run([os.path.join(JDK, "bin", "javac.exe"), "-encoding", "UTF-8", "--release", "8",
                    "-cp", cp, "-d", out, src, src2, src3, src4], capture_output=True, encoding="utf-8", errors="replace")
print("javac rc:", r.returncode)
print(r.stdout, r.stderr)
if r.returncode != 0:
    raise SystemExit(1)

jar_out = os.path.join(HERE, sys.argv[1] if len(sys.argv) > 1 else "alguiprobe-test.jar")
with zipfile.ZipFile(jar_out, "w", zipfile.ZIP_DEFLATED) as z:
    manifest = "Manifest-Version: 1.0\r\n\r\n"
    z.writestr("META-INF/MANIFEST.MF", manifest)
    for root, _, files in os.walk(out):
        for f in files:
            p = os.path.join(root, f)
            z.write(p, os.path.relpath(p, out).replace("\\", "/"))
    z.writestr("mcmod.info", '[{"modid":"alguiprobe","name":"ALGuiProbe","version":"1.0"}]')
print("built", jar_out, os.path.getsize(jar_out))
