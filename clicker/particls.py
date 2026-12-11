import math
import random
from pathlib import Path

from kivy.animation import Animation
from kivy.app import App
from kivy.core.audio import SoundLoader
from kivy.graphics import PushMatrix, PopMatrix, Rotate
from kivy.resources import resource_add_path, resource_find
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.image import Image


# =========================
# Настройки по умолчанию
# =========================
# count   сколько частиц за один выброс
# life    время жизни, сек: число или диапазон (min, max)
# size    начальный размер, px: число или диапазон (min, max)
# spread  на какое расстояние разлетаются, px: число или диапазон (min, max)

DUST_SOURCES = ["image/particle/dust.png"]
CHUNK_SOURCES = [f"image/particle/chunk_{i}.png" for i in (1, 2, 3)]
HIT_SOUNDS = ["hit_1", "hit_2", "hit_3"]

DUST_DEFAULTS = dict(count=6, life=(0.5, 0.9), size=(16, 36), spread=(40, 120))
CHUNK_DEFAULTS = dict(count=4, life=(0.6, 1.0), size=(14, 28), spread=(60, 180))

# Разрушение камня: больше частиц, крупнее, летят дальше, шире точка появления
DESTROY_DEFAULTS = dict(count=24, life=(0.7, 1.3), size=(24, 60),
                        spread=(100, 260), jitter=50)


def _pick(value):
    """Число -> оно же. Пара (min, max) -> случайное значение из диапазона."""
    if isinstance(value, (tuple, list)):
        return random.uniform(value[0], value[1])
    return value


# =========================
# Звуки
# =========================

class SoundBank:
    """Загружает звуки из папки sound/ при первом использовании."""

    def __init__(self):
        self._cache = {}

    def play(self, name, volume=1.0):
        if name not in self._cache:
            path = resource_find(f"sound/{name}.wav")
            self._cache[name] = SoundLoader.load(path) if path else None

        sound = self._cache[name]
        if sound is None:  # файла нет -> играем без звука
            return
        sound.volume = volume
        sound.stop()  # повторный клик перезапускает звук
        sound.play()


SOUNDS = SoundBank()


def play_sound(name, volume=1.0):
    """Проиграть звук sound/<name>.wav (удобно вызывать из main.py)."""
    SOUNDS.play(name, volume)


# =========================
# Частицы
# =========================

class Particle(Image):
    """
    Базовая частица. Подкласс описывает движение в make_animation().
    По завершении анимации (on_complete) частица сама удаляется из layout.
    """

    def __init__(self, origin, sources, life, size, spread, **kwargs):
        super().__init__(
            source=random.choice(sources),
            size_hint=(None, None), size=(size, size), **kwargs,
        )
        self.center = origin

        anim = self.make_animation(origin, size, life, spread)
        anim.bind(on_complete=self._on_complete)
        anim.start(self)

    def make_animation(self, origin, size, life, spread):
        raise NotImplementedError

    def _on_complete(self, animation, widget):
        if self.parent:
            self.parent.remove_widget(self)


class Dust(Particle):
    """Пыль: растёт, разлетается в случайную сторону и гаснет."""

    END_SCALE = 2.0

    def make_animation(self, origin, size, life, spread):
        end_size = size * self.END_SCALE
        angle = random.uniform(0, 2 * math.pi)
        # Позицию считаем от центра, иначе при росте размера частица «уезжает»
        cx = origin[0] + math.cos(angle) * spread
        cy = origin[1] + math.sin(angle) * spread
        return Animation(
            opacity=0,
            size=(end_size, end_size),
            pos=(cx - end_size / 2, cy - end_size / 2),
            d=life,
            t="out_quad",
        )


class Chunk(Particle):
    """Осколок камня: вылетает вверх-вбок, вращается, падает вниз и гаснет."""

    def make_animation(self, origin, size, life, spread):
        # Вращение: Image не умеет вращаться, поэтому оборачиваем canvas в Rotate
        with self.canvas.before:
            PushMatrix()
            self._rotation = Rotate(angle=0, origin=self.center)
        with self.canvas.after:
            PopMatrix()
        self.bind(pos=self._sync_origin, size=self._sync_origin)
        Animation(angle=random.uniform(-540, 540), d=life).start(self._rotation)

        half = size / 2
        x_end = origin[0] + random.uniform(-1, 1) * spread - half
        y_peak = origin[1] + random.uniform(0.3, 0.7) * spread - half
        y_end = origin[1] - random.uniform(0.2, 0.5) * spread - half

        # x: равномерный разлёт; y: подъём, затем падение (парабола)
        fly_x = Animation(x=x_end, d=life, t="out_quad")
        fly_y = (Animation(y=y_peak, d=life * 0.4, t="out_quad")
                 + Animation(y=y_end, d=life * 0.6, t="in_quad"))
        fade = Animation(opacity=1, d=life * 0.7) + Animation(opacity=0, d=life * 0.3)
        return fly_x & fly_y & fade

    def _sync_origin(self, *args):
        self._rotation.origin = self.center


# =========================
# Излучатель
# =========================

class ParticleRemitter:
    """
    Излучатель частиц двух видов: пыль и осколки камня.

    layout      куда добавлять частицы
    dust        переопределения для пыли, например dict(count=10)
    chunks      переопределения для осколков, например dict(life=1.2)
    hit_sounds  звуки удара (случайный на каждый burst); пустой список = без звука
    jitter      разброс точки появления (px) вокруг origin
    use_chunks  выпускать ли осколки камня в burst() (нужны image/particle/chunk_*.png)

    Пример:
        emitter = ParticleRemitter(layout, chunks=dict(count=6))
        emitter.burst(touch.pos)                 # пыль + осколки + звук
        emitter.emit_chunks(pos, count=2)        # только осколки
    """

    def __init__(self, layout, dust=None, chunks=None,
                 hit_sounds=HIT_SOUNDS, jitter=6, use_chunks=False):
        self.layout = layout
        self.use_chunks = use_chunks
        self.dust = {**DUST_DEFAULTS, **(dust or {})}
        self.chunks = {**CHUNK_DEFAULTS, **(chunks or {})}
        self.hit_sounds = list(hit_sounds)
        self.jitter = jitter

    def burst(self, origin, sound=True):
        """Эффект удара в точке origin: пыль (+ осколки, если use_chunks) и звук."""
        self.emit_dust(origin)
        if self.use_chunks:
            self.emit_chunks(origin)
        if sound and self.hit_sounds:
            play_sound(random.choice(self.hit_sounds))

    def destroy(self, origin):
        """Разрушение камня: большой взрыв пыли (и осколков, если use_chunks)."""
        self.emit_dust(origin, **DESTROY_DEFAULTS)
        if self.use_chunks:
            self.emit_chunks(origin, count=10, spread=(120, 280))

    def emit_dust(self, origin, **override):
        self._spawn(Dust, DUST_SOURCES, self.dust, origin, override)

    def emit_chunks(self, origin, **override):
        self._spawn(Chunk, CHUNK_SOURCES, self.chunks, origin, override)

    def _spawn(self, kind, sources, defaults, origin, override):
        cfg = {**defaults, **override}
        jitter = cfg.get("jitter", self.jitter)
        for _ in range(cfg["count"]):
            point = (
                origin[0] + random.uniform(-jitter, jitter),
                origin[1] + random.uniform(-jitter, jitter),
            )
            self.layout.add_widget(kind(
                point, sources,
                life=_pick(cfg["life"]),
                size=_pick(cfg["size"]),
                spread=_pick(cfg["spread"]),
            ))


# =========================
# Демо: клик мышью выпускает пыль, осколки и звук
# =========================

class DemoApp(App):

    def build(self):
        layout = FloatLayout()
        self.emitter = ParticleRemitter(layout)
        layout.bind(on_touch_down=lambda widget, touch: self.emitter.burst(touch.pos))
        return layout


if __name__ == "__main__":
    # папки image и sound лежат рядом с папкой проекта
    resource_add_path(str(Path(__file__).parent.parent))
    DemoApp().run()