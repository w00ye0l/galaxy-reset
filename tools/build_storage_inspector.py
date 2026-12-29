"""Rebuild the shared, read-only storage inventory DEX with Java 17 / SDK 36."""
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sdk = Path(os.environ['ANDROID_HOME'])
java = Path(os.environ['JAVA_HOME']) / 'bin'
with tempfile.TemporaryDirectory() as tmp:
    target = Path(tmp)
    sources = [ROOT / ('android/app/src/main/java/com/forholiday/galaxyreset/' + name + '.java')
               for name in ('StorageInspector', 'VideoStorageRepair')]
    subprocess.run([str(java / 'javac'), '-source', '11', '-target', '11', '-classpath', str(sdk / 'platforms/android-36/android.jar'), '-d', tmp, *map(str, sources)], check=True)
    subprocess.run([str(sdk / 'build-tools/36.1.0/d8'), '--min-api', '30', '--lib', str(sdk / 'platforms/android-36/android.jar'), '--output', tmp, *map(str, target.rglob('*.class'))], check=True)
    (ROOT / 'storage_inspector.dex').write_bytes((target / 'classes.dex').read_bytes())
