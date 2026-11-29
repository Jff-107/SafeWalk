"""Lanza SafeWalk protegido y lo publica temporalmente mediante Ngrok."""
import json
from collections import deque
import os
from pathlib import Path
import queue
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

ROOT = Path(__file__).resolve().parent


def terminate(process):
    if process is not None and process.poll() is None:
        if os.name == 'nt':
            subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            try:
                process.wait(timeout=5)
                return
            except subprocess.TimeoutExpired:
                pass
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def main():
    executable = shutil.which('ngrok')
    if not executable:
        print('No se encontró Ngrok. Instálalo desde https://ngrok.com/download y abre una terminal nueva.')
        return 1
    if '--check' in sys.argv:
        print('Ngrok está instalado. Vincúlalo con tu authtoken y luego inicia sin --check.')
        return 0
    with socket.socket() as probe:
        try:
            probe.bind(('127.0.0.1', 5050))
        except OSError:
            print('El puerto 5050 está ocupado. Cierra otra instancia de SafeWalk y vuelve a iniciar.')
            return 1

    outputs = ROOT / 'outputs'
    outputs.mkdir(exist_ok=True)
    server = tunnel = None
    with tempfile.TemporaryDirectory(prefix='ngrok_', dir=outputs) as directory:
        config = Path(directory) / 'connection.json'
        app_log_path = Path(directory) / 'app.log'
        tunnel_lines = deque(maxlen=40)
        config.write_text('{}', encoding='utf-8')
        key = secrets.token_urlsafe(32)
        env = dict(os.environ, SAFEWALK_HOST='127.0.0.1', SAFEWALK_PORT='5050',
                   SAFEWALK_MOBILE_KEY=key, SAFEWALK_MOBILE_CONFIG=str(config),
                   SAFEWALK_SECRET_KEY=secrets.token_hex(32))
        flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
        lines = queue.Queue(maxsize=500)
        try:
            print('Iniciando SafeWalk protegido en el puerto 5050. Mantén esta terminal abierta.', flush=True)
            app_log = app_log_path.open('w', encoding='utf-8')
            server = subprocess.Popen([sys.executable, str(ROOT / 'app.py')], cwd=ROOT,
                                     env=env, stdout=app_log, stderr=subprocess.STDOUT,
                                     creationflags=flags)
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                if server.poll() is not None:
                    raise RuntimeError('SafeWalk no inició. Comprueba las dependencias de .venv.')
                try:
                    with urllib.request.urlopen('http://127.0.0.1:5050/vincular', timeout=1):
                        break
                except OSError:
                    time.sleep(.5)
            else:
                raise RuntimeError('SafeWalk tardó demasiado en iniciar.')

            print('Abriendo túnel Ngrok…', flush=True)
            tunnel = subprocess.Popen([executable, 'http', '5050', '--log', 'stdout', '--log-format', 'json'],
                                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                      text=True, encoding='utf-8', errors='replace', creationflags=flags)

            def read_lines():
                for line in tunnel.stdout:
                    tunnel_lines.append(line.rstrip())
                    try:
                        lines.put_nowait(line)
                    except queue.Full:
                        pass

            threading.Thread(target=read_lines, daemon=True).start()
            deadline = time.monotonic() + 60
            public_url = None
            while time.monotonic() < deadline and tunnel.poll() is None:
                try:
                    line = lines.get(timeout=.5)
                except queue.Empty:
                    continue
                try:
                    record = json.loads(line)
                    message = ' '.join(str(record.get(key, '')) for key in ('msg', 'url', 'addr'))
                except ValueError:
                    message = line
                match = re.search(r'https://[a-zA-Z0-9.-]+\.ngrok(?:-free\.(?:app|dev)|\.app)', message)
                if match:
                    public_url = match.group(0).rstrip('.')
                    break
            if not public_url:
                raise RuntimeError('Ngrok no entregó un enlace. Verifica authtoken e Internet; ngrok muestra el detalle en su terminal.')

            # Ngrok can emit its endpoint URL immediately before reporting a conflict
            # with another session using the same account domain. Confirm it stayed up.
            time.sleep(1.5)
            if server.poll() is not None or tunnel.poll() is not None:
                details = list(tunnel_lines)[-12:]
                raise RuntimeError('Ngrok o SafeWalk se cerró al iniciar.\n' + '\n'.join(details))

            config.write_text(json.dumps({'url': public_url}), encoding='utf-8')
            print('\nEnlace público HTTPS:', flush=True)
            print(f'{public_url}/vincular#{key}', flush=True)
            print('\nAbre el enlace en laptop o celular y conserva la clave privada. La sesión termina con Ctrl+C.', flush=True)
            while server.poll() is None and tunnel.poll() is None:
                time.sleep(1)
            details = [f'SafeWalk exit={server.poll()}', f'Ngrok exit={tunnel.poll()}']
            if app_log_path.exists():
                app_output = app_log_path.read_text(encoding='utf-8', errors='replace').splitlines()
                details.extend(['Salida de SafeWalk:'] + app_output[-12:])
            details.extend(['Salida reciente de Ngrok:'] + list(tunnel_lines)[-12:])
            raise RuntimeError('Uno de los procesos se cerró.\n' + '\n'.join(details))
        except KeyboardInterrupt:
            print('\nCerrando SafeWalk y el túnel…')
        except RuntimeError as exc:
            print(f'Error: {exc}')
            return 1
        finally:
            terminate(tunnel)
            terminate(server)
            if tunnel is not None and tunnel.stdout is not None:
                tunnel.stdout.close()
            if 'app_log' in locals() and not app_log.closed:
                app_log.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
