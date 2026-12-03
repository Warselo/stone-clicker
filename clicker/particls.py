import math
import random
from pathlib import Path

from kivy.animation import Animation
from kivy.app import App
from kivy.resources import resource_add_path
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.image import Image


PARTICLE_SOURCE = "image/particle/dust.png"


def _pick(value):
    """Число -> оно же. Пара (min, max) -> случайное значение из диапазона."""
    if isinstance(value, (tuple, list)):
        return random.uniform(value[0], value[1])
    return value


class Particle(Image):
    """Одна частица: растёт, летит (если spread > 0), гаснет и удаляет себя."""

    def __init__(self, origin, life=0.5, size=32, end_scale=2.0,
                 spread=0, source=PARTICLE_SOURCE, **kwargs):
        super().__init__(
            source=source, size_hint=(None, None), size=(size, size), **kwargs
        )
        self.life = life
        self.center = origin

        # Конечные размер и позиция считаем от центра,
        # иначе при росте размера частица «уезжает» вправо-вверх
        end_size = size * end_scale
        distance = _pick(spread)
        angle = random.uniform(0, 2 * math.pi)
        end_center = (
            origin[0] + math.cos(angle) * distance,
            origin[1] + math.sin(angle) * distance,
        )

        anim = Animation(
            opacity=0,
            size=(end_size, end_size),
            pos=(end_center[0] - end_size / 2, end_center[1] - end_size / 2),
            d=life,
            t="out_quad",
        )
        anim.bind(on_complete=self._on_complete)
        anim.start(self)

    def _on_complete(self, animation, widget):
        # Анимация закончилась -> убираем частицу из layout
        if self.parent:
            self.parent.remove_widget(self)


class ParticleEmitter:
    """
    Излучатель частиц.

    count      сколько частиц за один emit()
    life       время жизни в секундах: число или диапазон (min, max)
    size       начальный размер в px: число или диапазон (min, max)
    end_scale  во сколько раз частица вырастет к концу жизни
    spread     на какое расстояние разлетаются: число или диапазон (0 = на месте)
    jitter     разброс точки появления (px) вокруг origin
    """

    def __init__(self, layout, count=20, life=0.5, size=32, end_scale=2.0,
                 spread=0, jitter=10, source=PARTICLE_SOURCE):
        self.layout = layout
        self.count = count
        self.life = life
        self.size = size
        self.end_scale = end_scale
        self.spread = spread
        self.jitter = jitter
        self.source = source

    def emit(self, origin, count=None, life=None, size=None, spread=None):
        """Выпускает частицы из точки origin. Аргументы переопределяют настройки излучателя."""
        count = self.count if count is None else count
        life = self.life if life is None else life
        size = self.size if size is None else size
        spread = self.spread if spread is None else spread

        for _ in range(count):
            point = (
                origin[0] + random.uniform(-self.jitter, self.jitter),
                origin[1] + random.uniform(-self.jitter, self.jitter),
            )
            self.layout.add_widget(Particle(
                point,
                life=_pick(life),
                size=_pick(size),
                end_scale=self.end_scale,
                spread=spread,
                source=self.source,
            ))


class ParticleRemiter(ParticleEmitter):
    """
    Совместимость с main.py: ParticleRemiter(layout) сразу выпускает частицы.

    layout       куда добавлять частицы (в main.py это GameScreen)
    start_point  точка выброса. Если не задана: центр камня (layout.ids.stone),
                 а если камня нет, центр самого layout.
    """

    def __init__(self, layout, start_point=None, count=6, life=(0.5, 0.9),
                 size=(16, 36), spread=(70, 170), **kwargs):
        super().__init__(
            layout, count=count, life=life, size=size, spread=spread, **kwargs
        )
        if start_point is None:
            start_point = self._find_origin(layout)
        self.emit(start_point)

    @staticmethod
    def _find_origin(layout):
        stone = getattr(layout, "ids", {}).get("stone")
        if stone is None:
            return layout.center
        # координаты камня (окно) -> локальные координаты layout
        return layout.to_widget(*stone.to_window(*stone.center))


# =========================
# Демо: клик мышью выпускает частицы
# =========================

class DemoApp(App):

    def build(self):
        layout = FloatLayout()
        self.emitter = ParticleEmitter(
            layout, count=30, life=(0.6, 1.2), size=(20, 60), spread=(40, 160)
        )
        layout.bind(on_touch_down=lambda widget, touch: self.emitter.emit(touch.pos))
        return layout


if __name__ == "__main__":
    # папка image лежит рядом с папкой проекта
    resource_add_path(str(Path(__file__).parent.parent))
    DemoApp().run()
    