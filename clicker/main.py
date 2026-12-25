import json
import random
from functools import partial
from pathlib import Path

from kivy.animation import Animation
from kivy.app import App
from kivy.clock import Clock
from kivy.core.text import LabelBase, DEFAULT_FONT
from kivy.core.window import Window
from kivy.properties import (
    NumericProperty, DictProperty, ObjectProperty, ListProperty,
    StringProperty, BooleanProperty,
)
from kivy.core.image import Image as CoreImage
from kivy.graphics import Color, Rectangle
from kivy.metrics import dp, sp
from kivy.uix.widget import Widget
from kivy.resources import resource_add_path, resource_find
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.screenmanager import ScreenManager, Screen, FadeTransition
from kivy.core.audio import SoundLoader
from kivy import platform

import particls


Window.size = (360, 780)

BASE_DIR = Path(__file__).parent

# Папка image лежит рядом с папкой clicker -> путь "image/..." работает
# независимо от того, откуда запущена игра
resource_add_path(str(BASE_DIR.parent))


# =========================
# Конфигурация (JSON)
# =========================

def load_json(filename):
    with open(BASE_DIR / filename, encoding="utf-8") as f:
        return json.load(f)


def parse_levels(levels):
    """Номер уровня = позиция в списке (с 1). Возвращает цели и награды."""
    targets = {i: lvl["target"] for i, lvl in enumerate(levels, start=1)}
    rewards = {i: lvl.get("reward", 0) for i, lvl in enumerate(levels, start=1)}
    return targets, rewards


CONFIG = load_json("config.json")
LEVELS, REWARDS = parse_levels(CONFIG["levels"])
SHOP_ITEMS = CONFIG["shop"]
# Уровни-боссы: номер уровня -> секунды (те, у кого в config.json есть "time")
BOSS_TIMES = {
    i: lvl["time"]
    for i, lvl in enumerate(CONFIG["levels"], start=1) if "time" in lvl
}
ACHIEVEMENTS = CONFIG["achievements"]

# Название в настройках -> картинка (None = родной фон экрана)
BACKGROUNDS = {
    "Классика": None,
    "Лес": "image/bg/bg_forest.png",
    "Пещера": "image/bg/bg_cave.png",
}

# Название в настройках -> файл фоновой музыки
MUSIC_TRACKS = {
    "Трек 1": "assets/audio/bg_game.mp3",
    "Трек 2": "assets/audio/bg_game_2.mp3",
    "Трек 3": "assets/audio/bg_game_3.mp3",
}


# Тема: (цвет акцента, оттенок кнопок)
THEMES = {
    "Золотая": ((1, 0.86, 0.45, 1), (1, 1, 1, 1)),
    "Аметист": ((0.9, 0.65, 1, 1), (1.5, 0.65, 1, 1)),
    "Ночная": ((0.55, 0.85, 1, 1), (0.6, 0.6, 0.7, 1)),
}


# =========================
# Анимированные виджеты
# =========================

class FitTextMixin(object):
    """
    Адаптивный текст: подбирает размер шрифта так, чтобы текст целиком
    помещался в виджет. Максимальный размер = font_size, заданный в kv;
    при нехватке места шрифт уменьшается (но не меньше min_font_size).
    Пересчёт идёт при смене текста и размера виджета (в т.ч. при смене окна).
    """

    fit_padding = NumericProperty(dp(6))   # запас по бокам, px
    min_font_size = NumericProperty(sp(9))  # нижняя граница шрифта, px

    _max_font = None

    def on_kv_post(self, base_widget):
        super().on_kv_post(base_widget)
        self._max_font = self.font_size
        self._fit_trigger = Clock.create_trigger(self._fit_text, -1)
        self.bind(
            text=self._fit_trigger,
            size=self._fit_trigger,
            font_name=self._fit_trigger,
        )
        self._fit_trigger()

    def _fit_text(self, *args):
        if not self.text or self.width < 2 or self.height < 2:
            return

        avail_w = max(self.width - 2 * self.fit_padding, 1)
        avail_h = self.height
        self.text_size = (None, None)  # измеряем текст без переноса

        def fits(size):
            self.font_size = size
            self.texture_update()
            w, h = self.texture_size
            return w <= avail_w and h <= avail_h

        hi = self._max_font
        if fits(hi):
            return  # влезает с максимальным размером

        lo = min(self.min_font_size, hi)
        for _ in range(8):  # бинарный поиск наибольшего подходящего размера
            mid = (lo + hi) / 2
            if fits(mid):
                lo = mid
            else:
                hi = mid
        self.font_size = lo
        self.texture_update()


class FitLabel(FitTextMixin, Label):
    """Надпись, текст которой всегда помещается в её размер."""


class AnimButton(FitTextMixin, Button):
    """Кнопка, которая тускнеет при нажатии и плавно возвращается.
    Текст на кнопке подгоняется под её размер."""

    def on_press(self):
        Animation.cancel_all(self, "opacity")
        Animation(opacity=0.6, d=0.06).start(self)

    def on_release(self):
        Animation(opacity=1, d=0.2).start(self)


class PulseLabel(Label):
    """Надпись, которая «подпрыгивает» (увеличивается и возвращается) при смене текста."""

    _base = None

    def on_kv_post(self, base_widget):
        super().on_kv_post(base_widget)
        self._base = self.font_size

    def on_text(self, *args):
        if self._base is None:
            return
        Animation.cancel_all(self, "font_size")
        self.font_size = self._base * 1.35
        Animation(font_size=self._base, d=0.3, t="out_quad").start(self)


class FloatingText(Label):
    """Всплывающая надпись «+N», летит вверх и исчезает."""

    def __init__(self, text, origin, **kwargs):
        super().__init__(
            text=text, font_size="30sp", bold=True,
            color=(1, 0.9, 0.5, 1),
            outline_width=2, outline_color=(0.1, 0.05, 0, 1),
            size_hint=(None, None), **kwargs,
        )
        self.texture_update()
        self.size = self.texture_size
        self.center = origin
        anim = Animation(y=self.y + 110, opacity=0, d=0.8, t="out_quad")
        anim.bind(on_complete=self._done)
        anim.start(self)

    def _done(self, *args):
        if self.parent:
            self.parent.remove_widget(self)


class CoverBackground(Widget):
    """
    Адаптивный фон (режим «cover»): картинка заполняет весь виджет без
    искажений, лишнее обрезается. Работает при любом размере окна.

    anchor_x / anchor_y (0..1) задают, какая часть картинки остаётся в кадре
    при обрезке: 0.5 = по центру, 0 = левый/нижний край, 1 = правый/верхний.
    """

    source = StringProperty("")
    anchor_x = NumericProperty(0.5)
    anchor_y = NumericProperty(0.5)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._texture = None
        with self.canvas:
            self._color = Color(1, 1, 1, 1)
            self._rect = Rectangle()
        self.bind(
            pos=self._update, size=self._update,
            anchor_x=self._update, anchor_y=self._update,
            source=self._load,
        )
        self._load()

    def _load(self, *args):
        path = resource_find(self.source) if self.source else None
        self._texture = CoreImage(path).texture if path else None
        self._update()

    def _update(self, *args):
        tex = self._texture
        if tex is None or self.width <= 0 or self.height <= 0:
            self._color.a = 0  # нет картинки -> ничего не рисуем
            return
        self._color.a = 1

        rect = self._rect
        rect.pos = self.pos
        rect.size = self.size
        rect.texture = tex

        # Масштаб «cover»: берём больший из двух коэффициентов
        tw, th = tex.size
        scale = max(self.width / tw, self.height / th)
        vis_u = self.width / (tw * scale)   # доля картинки по ширине в кадре
        vis_v = self.height / (th * scale)  # доля картинки по высоте в кадре
        u0 = (1 - vis_u) * self.anchor_x
        v0 = (1 - vis_v) * self.anchor_y
        u1, v1 = u0 + vis_u, v0 + vis_v

        # Переводим в координаты текстуры (с учётом её uvpos/uvsize)
        ux, uy = tex.uvpos
        sx, sy = tex.uvsize

        def m(fu, fv):
            return ux + sx * fu, uy + sy * fv

        rect.tex_coords = (*m(u0, v0), *m(u1, v0), *m(u1, v1), *m(u0, v1))


# =========================
# Главное меню
# =========================

class MenuScreen(Screen):

    def start_game(self):
        self.manager.current = "game"

    def open_shop(self):
        self.manager.current = "shop"

    def open_settings(self):
        self.manager.current = "settings"

    def open_achievements(self):
        self.manager.current = "achievements"


# =========================
# Игровая страница
# =========================

class GameScreen(Screen):

    clicks = NumericProperty(0)
    level = NumericProperty(1)
    level_targets = DictProperty(LEVELS)

    MAX_LEVEL = len(LEVELS)

    is_boss = BooleanProperty(False)
    time_left = NumericProperty(0)
    _timer = None  # событие Clock, пока идёт бой с боссом

    def on_level(self, instance, level):
        self.stop_timer()
        self.is_boss = level in BOSS_TIMES
        self.time_left = BOSS_TIMES.get(level, 0)

    def start_timer(self):
        if self.is_boss and self._timer is None:
            self._timer = Clock.schedule_interval(self.tick, 0.1)

    def stop_timer(self):
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def tick(self, dt):
        self.time_left = max(self.time_left - dt, 0)
        if self.time_left == 0:
            self.lose()

    def lose(self):
        """Не успел убить босса -> экран поражения."""
        self.stop_timer()
        self.manager.get_screen("lose").boss_level = self.level
        self.manager.current = "lose"

    def restart_boss(self):
        self.stop_timer()
        self.clicks = 0
        self.time_left = BOSS_TIMES[self.level]
        self.ids.stone.reset(self.level_targets[self.level], animate=True)

    def on_pre_leave(self, *args):
        # Ушли из боя (например, в меню) -> босс начинается заново
        if self._timer is not None:
            self.restart_boss()

    def next_level(self):
        target = self.level_targets[self.level]

        if self.clicks < target:
            return

        self.stop_timer()  # босс побеждён вовремя

        # Уровень пройден -> награда монетами
        app = App.get_running_app()
        app.add_coins(REWARDS[self.level])
        app.add_stat("best_level", self.level)
        particls.play_sound("coin")
        self.ids.stone.destroy_fx()  # камень разрушен -> взрыв частиц

        # Последний уровень пройден -> экран победы
        if self.level >= self.MAX_LEVEL:
            particls.play_sound("win")
            self.manager.get_screen("win").final_level = self.level
            self.manager.current = "win"
            return

        particls.play_sound("levelup")
        self.level += 1
        self.clicks = 0
        self.ids.stone.reset(self.level_targets[self.level], animate=True)

    def back_to_menu(self):
        App.get_running_app().save_achievements()  # счётчик ударов
        self.manager.current = "menu"

    def on_hit(self, power=1):
        if self.manager.current != "game":
            return  # бой уже окончен, идёт переход на другой экран
        self.start_timer()  # отсчёт начинается с первого удара
        self.clicks += power
        self.next_level()


# =========================
# Магазин
# =========================

class ProductCard(BoxLayout):
    shop = ObjectProperty(None)
    item_id = StringProperty("")
    title = StringProperty("")
    description = StringProperty("")
    image = StringProperty("")
    status_text = StringProperty("")
    button_text = StringProperty("")
    can_buy = BooleanProperty(False)


class ShopScreen(Screen):

    def on_pre_enter(self, *args):
        self.refresh(animate=True)

    def refresh(self, animate=False):
        app = App.get_running_app()
        grid = self.ids.grid
        grid.clear_widgets()

        for index, item in enumerate(SHOP_ITEMS):
            owned = app.purchases.get(item["id"], 0)
            maxed = owned >= item["max"]
            price = app.item_price(item)

            card = ProductCard(
                shop=self,
                item_id=item["id"],
                title=item["name"],
                description=item["description"],
                image=item["image"],
                status_text=f"Куплено: {owned}/{item['max']}",
                button_text="Максимум" if maxed else f"Купить за {price}",
                can_buy=(not maxed) and app.coins >= price,
            )
            if animate:
                # Карточки по очереди плавно появляются
                card.opacity = 0
                Clock.schedule_once(partial(self._show_card, card), index * 0.08)
            grid.add_widget(card)

    @staticmethod
    def _show_card(card, dt):
        Animation(opacity=1, d=0.3).start(card)

    def buy(self, item_id):
        app = App.get_running_app()
        item = next(i for i in SHOP_ITEMS if i["id"] == item_id)
        if app.buy_item(item):
            particls.play_sound("buy")
            self.refresh(animate=False)

    def back_to_menu(self):
        self.manager.current = "menu"


# =========================
# Камень
# =========================

class Stone(Button):
    game_screen = ObjectProperty(None)
    remitter = None
    touch_pos = (0, 0)

    def __init__(self, hp=10, **kwargs):
        self.hp = hp
        super().__init__(**kwargs)

    def on_touch_down(self, touch):
        self.touch_pos = touch.pos  # точка клика
        return super().on_touch_down(touch)

    def on_kv_post(self, base_widget):
        # Ищем экран, в котором лежит камень
        parent = self.parent
        while parent and not isinstance(parent, Screen):
            parent = parent.parent
        self.game_screen = parent

        self.base_size = tuple(self.size)
        # HP первого уровня берём из конфига
        self.hp = self.game_screen.level_targets[self.game_screen.level]
        self.max_hp = self.hp
        super().on_kv_post(base_widget)

    def click(self):
        app = App.get_running_app()
        app.add_stat("total_clicks", 1)
        power = app.click_power
        self.hp -= power
        k = max(self.hp / self.max_hp, 0.2)
        w, h = int(self.base_size[0] * k), int(self.base_size[1] * k)

        # Сбрасываем прошлую анимацию: иначе при быстрых кликах они накладываются
        Animation.cancel_all(self)

        # Удар: камень быстро «сжимается», потом пружинит до нового размера
        (Animation(size=(w * 0.9, h * 0.9), d=0.05, t="out_quad")
         + Animation(size=(w, h), d=0.3, t="out_back")).start(self)

        # Вспышка: на миг тускнеет и обязательно возвращается к 1
        (Animation(opacity=0.75, d=0.04) + Animation(opacity=1, d=0.2)).start(self)

        self.spawn_fx(power)
        self.game_screen.on_hit(power)

    def spawn_fx(self, power):
        layer = self.parent  # FloatLayout, в котором лежит камень
        if layer is None:
            return

        # Излучатель создаётся один раз и переиспользуется
        if self.remitter is None:
            self.remitter = particls.ParticleRemitter(layer)

        origin = self.touch_pos
        self.remitter.burst(origin)  # пыль + осколки + звук удара
        layer.add_widget(FloatingText(
            f"+{power}",
            (origin[0] + random.randint(-40, 40), origin[1] + 40),
        ))

    def destroy_fx(self):
        layer = self.parent
        if layer is None:
            return
        if self.remitter is None:
            self.remitter = particls.ParticleRemitter(layer)
        self.remitter.destroy(self.center)

    def reset(self, hp, animate=False):
        Animation.cancel_all(self)
        self.hp = hp
        self.max_hp = hp
        self.opacity = 1
        if animate:
            # Новый камень «вырастает» с пружиной
            self.size = (self.base_size[0] * 0.3, self.base_size[1] * 0.3)
            self.opacity = 0
            Animation(size=self.base_size, opacity=1, d=0.5, t="out_back").start(self)
        else:
            self.size = self.base_size


# =========================
# Победная страница
# =========================

class WinScreen(Screen):
    final_level = NumericProperty(10)

    def on_pre_enter(self, *args):
        for widget in (self.ids.title, self.ids.info):
            widget.opacity = 0
        Animation(opacity=1, d=0.8).start(self.ids.title)
        Clock.schedule_once(
            lambda dt: Animation(opacity=1, d=0.8).start(self.ids.info), 0.4
        )

    def back_to_menu(self):
        # Сбрасываем уровни; монеты и покупки остаются
        game = self.manager.get_screen("game")
        game.level = 1
        game.clicks = 0
        game.ids.stone.reset(game.level_targets[1])

        self.manager.current = "menu"


# =========================
# Поражение
# =========================

class LoseScreen(Screen):
    boss_level = NumericProperty(8)

    def reset_boss(self):
        # Уровень не меняется: босс снова с полным HP и временем
        self.manager.get_screen("game").restart_boss()

    def retry(self):
        self.reset_boss()
        self.manager.current = "game"

    def back_to_menu(self):
        self.reset_boss()  # «Играть» в меню вернёт к этому же боссу
        self.manager.current = "menu"


# =========================
# Настройки
# =========================

class SettingsScreen(Screen):
    """Слайдеры громкости связаны с app.music_volume и app.sfx_volume в clicker.kv."""

    def test_sfx(self):
        # Пример звука при отпускании слайдера «Звуки»
        particls.play_sound("hit_1")

    def back_to_menu(self):
        App.get_running_app().save_progress()
        self.manager.current = "menu"


# =========================
# Достижения
# =========================

class AchievementCard(BoxLayout):
    title = StringProperty("")
    description = StringProperty("")
    image = StringProperty("")
    unlocked = BooleanProperty(False)


class AchievementsScreen(Screen):

    def on_pre_enter(self, *args):
        self.refresh()

    def refresh(self):
        app = App.get_running_app()
        grid = self.ids.grid
        grid.clear_widgets()

        for item in ACHIEVEMENTS:
            grid.add_widget(AchievementCard(
                title=item["name"],
                description=item["description"],
                image=f"image/achievements/{item['id']}.png",
                unlocked=item["id"] in app.unlocked,
            ))

        self.ids.summary.text = f"Получено: {len(app.unlocked)}/{len(ACHIEVEMENTS)}"
        self.ids.scroll.scroll_y = 1  # всегда открываем с начала списка

    def back_to_menu(self):
        self.manager.current = "menu"


# =========================
# Приложение
# =========================

class ClickerApp(App):

    coins = NumericProperty(0)
    click_power = NumericProperty(1)
    reward_percent = NumericProperty(0)
    purchases = DictProperty({})

    music_volume = NumericProperty(0.5)  # громкость музыки 0..1
    sfx_volume = NumericProperty(1.0)    # громкость звуков 0..1
    background = StringProperty("Классика")
    music_track = StringProperty("Трек 1")

    theme = StringProperty("Золотая")
    accent = ListProperty(THEMES["Золотая"][0])
    button_tint = ListProperty(THEMES["Золотая"][1])

    sound = None  # фоновая музыка (None, если не загрузилась)

    unlocked = ListProperty([])  # id полученных достижений
    stats = DictProperty({})     # total_clicks, coins_earned, best_level

    # ---- фон ----

    def next_background(self):
        names = list(BACKGROUNDS)
        self.background = names[(names.index(self.background) + 1) % len(names)]

    def bg_source(self, name, default):
        return BACKGROUNDS[name] or default

    # ---- тема ----

    def next_theme(self):
        names = list(THEMES)
        self.theme = names[(names.index(self.theme) + 1) % len(names)]

    def on_theme(self, instance, name):
        self.accent, self.button_tint = THEMES[name]

    # ---- музыка и звуки ----

    def next_music(self):
        names = list(MUSIC_TRACKS)
        self.music_track = names[(names.index(self.music_track) + 1) % len(names)]

    def on_music_track(self, instance, name):
        # До запуска окна (при загрузке сохранения) музыку включит on_start
        if self.root is not None:
            self.start_music()

    def stop_music(self):
        if self.sound is None:
            return
        self.sound.loop = False
        self.sound.stop()
        self.sound.unload()
        self.sound = None

    def start_music(self):
        self.stop_music()  # иначе треки будут играть одновременно

        # resource_find ищет файл относительно корня проекта, а не папки запуска
        filename = MUSIC_TRACKS[self.music_track]
        path = resource_find(filename)
        if path is None:
            print(f"Музыка: файл {filename} не найден")
            return

        self.sound = SoundLoader.load(path)
        if self.sound is None:
            print("Музыка: формат не поддерживается, конвертируй файл в .ogg или .wav")
            return

        self.sound.loop = True
        self.sound.volume = self.music_volume
        self.sound.play()

    def on_music_volume(self, instance, value):
        if self.sound is not None:
            self.sound.volume = value

    def on_sfx_volume(self, instance, value):
        particls.set_sfx_volume(value)

    def on_start(self):
        # Вызывается после build(), когда окно и аудио уже готовы
        self.start_music()
        self.check_achievements()  # засчитываем то, что уже куплено

    def on_stop(self):
        self.save_progress()
        self.save_achievements()

    def on_pause(self):
        # На телефоне свёрнутое приложение могут закрыть без on_stop
        self.save_progress()
        self.save_achievements()
        return True

    # ---- достижения ----

    def achievements_path(self):
        return Path(self.user_data_dir) / "achievements.json"

    def load_achievements(self):
        try:
            with open(self.achievements_path(), encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        self.unlocked = list(data.get("unlocked", []))
        self.stats = dict(data.get("stats", {}))

    def save_achievements(self):
        data = {"unlocked": list(self.unlocked), "stats": dict(self.stats)}
        try:
            Path(self.user_data_dir).mkdir(parents=True, exist_ok=True)
            with open(self.achievements_path(), "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except OSError:
            pass

    def add_stat(self, name, value):
        if name == "best_level":
            self.stats[name] = max(self.stats.get(name, 0), value)
        else:
            self.stats[name] = self.stats.get(name, 0) + value
        self.check_achievements()

    def stat_value(self, name):
        if name == "items_bought":
            return sum(self.purchases.values())
        if name.startswith("item:"):
            return self.purchases.get(name.split(":", 1)[1], 0)
        return self.stats.get(name, 0)

    def check_achievements(self):
        new = [
            item for item in ACHIEVEMENTS
            if item["id"] not in self.unlocked
            and self.stat_value(item["stat"]) >= item["goal"]
        ]
        for index, item in enumerate(new):
            self.unlocked.append(item["id"])
            self.show_toast(f"Достижение: {item['name']}", index)
        if new:
            self.save_achievements()

    def show_toast(self, text, index=0):
        """Всплывающее сообщение вверху окна поверх любого экрана."""
        toast = Label(
            text=text, font_size="20sp", bold=True, color=self.accent,
            outline_width=2, outline_color=(0.1, 0.05, 0, 1),
            size_hint=(None, None), size=(Window.width, dp(36)),
            pos=(0, Window.height - dp(44) - index * dp(34)),
        )
        Window.add_widget(toast)
        anim = Animation(d=1.6) + Animation(opacity=0, d=0.6)
        anim.bind(on_complete=lambda *args: Window.remove_widget(toast))
        anim.start(toast)

    # ---- сохранение ----

    def save_path(self):
        return Path(self.user_data_dir) / "save.json"

    def load_progress(self):
        try:
            with open(self.save_path(), encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        self.coins = int(data.get("coins", 0))
        self.purchases = dict(data.get("purchases", {}))
        self.music_volume = float(data.get("music_volume", 0.5))
        self.sfx_volume = float(data.get("sfx_volume", 1.0))
        if data.get("background") in BACKGROUNDS:
            self.background = data["background"]
        if data.get("music_track") in MUSIC_TRACKS:
            self.music_track = data["music_track"]
        if data.get("theme") in THEMES:
            self.theme = data["theme"]

    def save_progress(self):
        data = {
            "coins": self.coins,
            "purchases": dict(self.purchases),
            "music_volume": self.music_volume,
            "sfx_volume": self.sfx_volume,
            "background": self.background,
            "music_track": self.music_track,
            "theme": self.theme,
        }
        try:
            Path(self.user_data_dir).mkdir(parents=True, exist_ok=True)
            with open(self.save_path(), "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
        except OSError:
            pass

    # ---- экономика ----

    def recalc_stats(self):
        power, percent = 1, 0
        for item in SHOP_ITEMS:
            count = self.purchases.get(item["id"], 0)
            if item["effect"] == "click_power":
                power += item["value"] * count
            elif item["effect"] == "reward_percent":
                percent += item["value"] * count
        self.click_power = power
        self.reward_percent = percent

    def item_price(self, item):
        owned = self.purchases.get(item["id"], 0)
        return item["price"] + item.get("price_step", 0) * owned

    def add_coins(self, base_reward):
        gained = round(base_reward * (1 + self.reward_percent / 100))
        self.coins += gained
        self.add_stat("coins_earned", gained)
        self.save_progress()
        return gained

    def buy_item(self, item):
        owned = self.purchases.get(item["id"], 0)
        price = self.item_price(item)

        if owned >= item["max"] or self.coins < price:
            return False

        self.coins -= price
        self.purchases[item["id"]] = owned + 1
        self.recalc_stats()
        self.save_progress()
        self.check_achievements()
        return True

    def reset_progress(self):
        # Громкость не сбрасываем: это настройки, а не прогресс
        self.coins = 0
        self.purchases = {}
        self.recalc_stats()
        self.save_progress()

        # Сброс достижений
        self.unlocked = []
        self.stats = {}
        self.save_achievements()

        # Сброс уровней
        game = self.root.get_screen("game")
        game.level = 1
        game.clicks = 0
        game.ids.stone.reset(game.level_targets[1])

    # ---- запуск ----

    def build(self):
        self.title = "Каменный кликер"
        self.load_progress()
        self.load_achievements()
        self.recalc_stats()

        screen_manager = ScreenManager(transition=FadeTransition(duration=0.25))
        screen_manager.add_widget(MenuScreen(name="menu"))
        screen_manager.add_widget(GameScreen(name="game"))
        screen_manager.add_widget(ShopScreen(name="shop"))
        screen_manager.add_widget(SettingsScreen(name="settings"))
        screen_manager.add_widget(WinScreen(name="win"))
        screen_manager.add_widget(LoseScreen(name="lose"))
        screen_manager.add_widget(AchievementsScreen(name="achievements"))

        return screen_manager


if __name__ == "__main__":
    ClickerApp().run()