import json
from pathlib import Path

from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.screenmanager import ScreenManager, Screen
from kivy.core.window import Window
from kivy.properties import (
    NumericProperty, DictProperty, ObjectProperty,
    StringProperty, BooleanProperty,
)


Window.size = (1200, 800)

BASE_DIR = Path(__file__).parent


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
# Главное меню
# =========================

class MenuScreen(Screen):

    def start_game(self):
        self.manager.current = "game"

    def open_shop(self):
        self.manager.current = "shop"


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

        # Последний уровень пройден -> экран победы
        if self.level >= self.MAX_LEVEL:
            self.manager.get_screen("win").final_level = self.level
            self.manager.current = "win"
            return

        self.level += 1
        self.clicks = 0
        self.ids.stone.reset(self.level_targets[self.level])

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
        self.refresh()

    def refresh(self):
        """Перестраивает карточки товаров по текущему состоянию."""
        app = App.get_running_app()
        grid = self.ids.grid
        grid.clear_widgets()

        for item in SHOP_ITEMS:
            owned = app.purchases.get(item["id"], 0)
            maxed = owned >= item["max"]
            price = app.item_price(item)

            grid.add_widget(ProductCard(
                shop=self,
                item_id=item["id"],
                title=item["name"],
                description=item["description"],
                image=item["image"],
                status_text=f"Куплено: {owned}/{item['max']}",
                button_text="Максимум" if maxed else f"Купить за {price}",
                can_buy=(not maxed) and app.coins >= price,
            ))

    def buy(self, item_id):
        app = App.get_running_app()
        item = next(i for i in SHOP_ITEMS if i["id"] == item_id)
        if app.buy_item(item):
            self.refresh()

    def back_to_menu(self):
        self.manager.current = "menu"


# =========================
# Камень
# =========================

class Stone(Button):
    game_screen = ObjectProperty(None)

    def __init__(self, hp=10, **kwargs):
        self.hp = hp
        super().__init__(**kwargs)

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

        self.size = (int(self.base_size[0] * k), int(self.base_size[1] * k))
        self.game_screen.on_hit(power)

    def reset(self, hp):
        self.size = self.base_size
        self.hp = hp
        self.max_hp = hp


# =========================
# Победная страница
# =========================

class WinScreen(Screen):
    final_level = NumericProperty(10)

    def back_to_menu(self):
        # Сбрасываем уровни; монеты и покупки остаются
        game = self.manager.get_screen("game")
        game.level = 1
        game.clicks = 0
        game.ids.stone.reset(game.level_targets[1])

        self.manager.current = "menu"


# =========================
# Приложение
# =========================

class ClickerApp(App):

    coins = NumericProperty(0)
    click_power = NumericProperty(1)
    reward_percent = NumericProperty(0)
    purchases = DictProperty({})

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

    # ---- запуск ----

    def build(self):
        self.title = "Каменный кликер"
        self.load_progress()
        self.recalc_stats()

        screen_manager = ScreenManager()
        screen_manager.add_widget(MenuScreen(name="menu"))
        screen_manager.add_widget(GameScreen(name="game"))
        screen_manager.add_widget(ShopScreen(name="shop"))
        screen_manager.add_widget(WinScreen(name="win"))

        return screen_manager


if __name__ == "__main__":
    ClickerApp().run()
