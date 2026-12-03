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
        anim = Animation(opacity=0, d=2)
        anim &= Animation(size=(self.size[0]*2, self.size[1]*2))
        anim &= Animation(center_x = self.center_x)
        anim &= Animation(center_y = self.center_y)
        
        anim.start(self)


def generate_particles(layout, touch):

    start_point = touch.pos

    for i in range(50):
        layout.add_widget(Particle(size=(
                                    random.randint(35, 100), random.randint(35, 100)),
                                    center_x=start_point[0]+random.randint(-10, 10), center_y=start_point[1]+random.randint(-10, 10)
                                ))


class ParticleRemiter():
    def __init__(self, layout, start_point=(0, 0)):
        self.layout = layout
        self.start_point = start_point
        self.generate()
        print(self.layout)

    def generate(self):
        
        for i in range(50):
            self.layout.add_widget(Particle(size=(
                                        random.randint(35, 100), random.randint(35, 100)),
                                        center_x=self.start_point[0]+random.randint(-10, 10), center_y=self.start_point[1]+random.randint(-10, 10)
                                    ))


class MyApp(App):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    def build(self):
        layout = FloatLayout()
        partial = ParticleRemiter(layout)
        
        return layout

if __name__ == "__main__":
    app = MyApp()
    app.run()
