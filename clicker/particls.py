from kivy.uix.accordion import Animation
from kivy.uix.accordion import Widget
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.actionbar import partial
from kivy.uix.bubble import Image
from kivy.animation import Animation
from kivy.app import App
import random



LIFE_DEF = 0.5



class Particle(Image):
    def __init__(self, life=LIFE_DEF, **kwargs):
        super().__init__(**kwargs)
        self.source = "image/particle/dust.png"
        self.size_hint = (None, None)
        self.life = life
        self.animation()

    def animation(self):
        anim = Animation(opacity=0.1, d=2)
        anim.start(self)


class MyApp(App):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    def build(self):
        layout = FloatLayout()

        for i in range(50):
            layout.add_widget(Particle(size=(random.randint(35, 100), random.randint(35, 100)), x=random.randint(0, 1700), y=random.randint(0, 500)))

        return layout


app = MyApp()
app.run()
