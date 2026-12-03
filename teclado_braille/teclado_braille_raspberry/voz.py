"""Voz con eSpeak NG sin bloquear la lectura del teclado."""
import queue
import subprocess
import threading


class Voz:
    def __init__(self, comando=("espeak-ng", "-v", "es", "-s", "165", "--")):
        self.comando = list(comando)
        self.cola = queue.Queue()
        self.candado = threading.Lock()
        self.proceso = None
        self.turno = 0
        self.disponible = True
        threading.Thread(target=self._trabajar, daemon=True).start()

    def decir(self, texto, interrumpir=False):
        """Encola un texto. Con interrumpir=True corta lo que se esté diciendo."""
        if interrumpir:
            self.callar()
        self.cola.put((self.turno, texto))

    def callar(self):
        with self.candado:
            self.turno += 1
            if self.proceso and self.proceso.poll() is None:
                self.proceso.kill()

    def esperar(self):
        self.cola.join()

    def _trabajar(self):
        while True:
            turno, texto = self.cola.get()
            try:
                with self.candado:
                    if turno != self.turno or not self.disponible:
                        continue
                    self.proceso = subprocess.Popen(
                        self.comando + [texto],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self.proceso.wait()
            except FileNotFoundError:
                self.disponible = False
                print("[Aviso] espeak-ng no está instalado, no se puede hablar.")
            except OSError as e:
                print(f"Error al reproducir audio: {e}")
            finally:
                self.cola.task_done()
