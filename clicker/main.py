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
    NumericProperty, DictProperty, ObjectProperty,
    StringProperty, BooleanProperty,
)
from kivy.resources import resource_add_path, resource_find
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.screenmanager import ScreenManager, Screen, FadeTransition
from kivy.core.audio import SoundLoader

import particls


Window.size = (1200, 800)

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


# =========================
# Анимированные виджеты
# =========================

class AnimButton(Button):
    """Кнопка, которая тускнеет при нажатии и плавно возвращается."""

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


# =========================
# Игровая страница
# =========================

class GameScreen(Screen):

    clicks = NumericProperty(0)
    level = NumericProperty(1)
    level_targets = DictProperty(LEVELS)

    MAX_LEVEL = len(LEVELS)

    def next_level(self):
        target = self.level_targets[self.level]

        if self.clicks < target:
            return

        # Уровень пройден -> награда монетами
        App.get_running_app().add_coins(REWARDS[self.level])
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
        self.manager.current = "menu"

    def on_hit(self, power=1):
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
        power = App.get_running_app().click_power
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
# Настройки
# =========================

class SettingsScreen(Screen):

    def new_value(self, value):
        # Громкость музыки: слайдер 0..100 -> 0..1
        sound = App.get_running_app().sound
        if sound is not None:
            sound.volume = value / 100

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

    sound = None  # фоновая музыка (None, если не загрузилась)

    # ---- музыка ----

    def start_music(self):
        # resource_find ищет файл относительно корня проекта, а не папки запуска
        path = resource_find("assets/audio/bg_game.mp3")
        if path is None:
            print("Музыка: файл assets/audio/bg_game.mp3 не найден")
            return

        self.sound = SoundLoader.load(path)
        if self.sound is None:
            print("Музыка: формат не поддерживается, конвертируй файл в .ogg или .wav")
            return

        self.sound.loop = True
        self.sound.play()

    def on_start(self):
        # Вызывается после build(), когда окно и аудио уже готовы
        self.start_music()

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

    def save_progress(self):
        data = {"coins": self.coins, "purchases": dict(self.purchases)}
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
        return True

    def reset_progress(self):
        self.coins = 0
        self.purchases = {}
        self.recalc_stats()
        self.save_progress()

        # Сброс уровней
        game = self.root.get_screen("game")
        game.level = 1
        game.clicks = 0
        game.ids.stone.reset(game.level_targets[1])

    # ---- запуск ----

    def build(self):
        self.title = "Каменный кликер"
        self.load_progress()
        self.recalc_stats()

        screen_manager = ScreenManager(transition=FadeTransition(duration=0.25))
        screen_manager.add_widget(MenuScreen(name="menu"))
        screen_manager.add_widget(GameScreen(name="game"))
        screen_manager.add_widget(ShopScreen(name="shop"))
        screen_manager.add_widget(SettingsScreen(name="settings"))
        screen_manager.add_widget(WinScreen(name="win"))

        return screen_manager


if __name__ == "__main__":
    ClickerApp().run()