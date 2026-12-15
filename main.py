"""程式進入點：python main.py"""
import pygame
from pygame._sdl2.video import Window, WINDOWPOS_CENTERED

import sfx
from config import SCREEN_W, SCREEN_H, FPS
from game import Game
from music import MusicPlayer
from renderer import Renderer


def toggle_fullscreen():
    """切換全螢幕。SCALED 模式切回視窗時 SDL 會把視窗留在放大後的尺寸，所以手動縮回原本大小並置中。"""
    pygame.display.toggle_fullscreen()
    if not pygame.display.is_fullscreen():
        window = Window.from_display_module()
        window.size = (SCREEN_W, SCREEN_H)
        window.position = WINDOWPOS_CENTERED


def main():
    pygame.init()
    # SCALED：畫面固定是 SCREEN_W x SCREEN_H，全螢幕時由 SDL 等比例放大（多出來的地方補黑邊），
    # 滑鼠座標也會自動換算，所以遊戲其他地方都不用改。
    screen = pygame.display.set_mode((SCREEN_W, SCREEN_H), pygame.SCALED)
    pygame.display.set_caption("地牢探索 Dungeon Crawler")
    pygame.key.stop_text_input()     # 只有輸入名字時才開啟文字輸入（避免輸入法吃掉 WASD）
    clock = pygame.time.Clock()

    game = Game()
    game.display_toggle = toggle_fullscreen
    game.music = MusicPlayer.create(game.profile)
    sfx.init(game.profile)
    if game.profile.fullscreen:      # 上次是全螢幕就直接用全螢幕開
        toggle_fullscreen()
    renderer = Renderer(game, screen)
    while game.running:
        dt = min(clock.tick(FPS) / 1000, 0.05)   # 限制 dt，視窗被拖動時不會一次跳太多
        for event in pygame.event.get():
            game.handle_event(event)
        if game.state == "playing":
            game.update(dt, game.poll_controls())
        if game.music:
            game.music.update(game)
        renderer.draw()
        pygame.display.flip()
    pygame.quit()


if __name__ == "__main__":
    main()
