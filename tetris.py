import curses
import locale
import random
import time

WIDTH, HEIGHT = 10, 20          # field size
MIN_ROWS, MIN_COLS = 24, 52     # minimum terminal size

SHAPES = {
    "I": [[1, 1, 1, 1]],
    "O": [[1, 1],
          [1, 1]],
    "T": [[0, 1, 0],
          [1, 1, 1]],
    "S": [[0, 1, 1],
          [1, 1, 0]],
    "Z": [[1, 1, 0],
          [0, 1, 1]],
    "J": [[1, 0, 0],
          [1, 1, 1]],
    "L": [[0, 0, 1],
          [1, 1, 1]],
}
COLOR_IDS = {"I": 1, "O": 2, "T": 3, "S": 4, "Z": 5, "J": 6, "L": 7}
GHOST_COLOR = 8

LINE_SCORES = {1: 100, 2: 300, 3: 500, 4: 800}


def rotate_matrix(shape):
    """Matrix 90° rotation clockwise"""
    return [list(row) for row in zip(*shape[::-1])]


# ---------------------------------------------------------------- GAME LOGIC

class Piece:
    def __init__(self, kind):
        self.kind = kind
        self.shape = [row[:] for row in SHAPES[kind]]
        self.color = COLOR_IDS[kind]
        self.x = WIDTH // 2 - len(self.shape[0]) // 2
        self.y = 0

    def cells(self, shape=None, x=None, y=None):
        """Coordinates of occupied cells (you can "try out" a different shape/position)."""
        shape = self.shape if shape is None else shape
        x = self.x if x is None else x
        y = self.y if y is None else y
        for r, row in enumerate(shape):
            for c, filled in enumerate(row):
                if filled:
                    yield x + c, y + r


class Board:
    def __init__(self):
        self.grid = [[0] * WIDTH for _ in range(HEIGHT)]

    def fits(self, cells):
        for x, y in cells:
            if x < 0 or x >= WIDTH or y >= HEIGHT:
                return False
            if y >= 0 and self.grid[y][x]:
                return False
        return True

    def lock(self, piece):
        for x, y in piece.cells():
            if y >= 0:
                self.grid[y][x] = piece.color

    def clear_lines(self):
        remaining = [row for row in self.grid if not all(row)]
        cleared = HEIGHT - len(remaining)
        self.grid = [[0] * WIDTH for _ in range(cleared)] + remaining
        return cleared


class Game:
    def __init__(self):
        self.board = Board()
        self.bag = []
        self.current = self._new_piece()
        self.next = self._new_piece()
        self.score = 0
        self.lines = 0
        self.level = 1
        self.game_over = False
        self.paused = False

    def _new_piece(self):
        # "Bag of 7": each piece appears exactly once in every 7 pieces
        if not self.bag:
            self.bag = list(SHAPES)
            random.shuffle(self.bag)
        return Piece(self.bag.pop())

    @property
    def drop_interval(self):
        """Seconds between automatic DOWN moves"""
        return max(0.08, 0.8 - (self.level - 1) * 0.07)

    def move(self, dx, dy):
        p = self.current
        if self.board.fits(p.cells(x=p.x + dx, y=p.y + dy)):
            p.x += dx
            p.y += dy
            return True
        return False

    def rotate(self):
        p = self.current
        new_shape = rotate_matrix(p.shape)
        # Wall kicks
        for kick in (0, -1, 1, -2, 2):
            if self.board.fits(p.cells(shape=new_shape, x=p.x + kick)):
                p.shape = new_shape
                p.x += kick
                return

    def soft_drop(self):
        if self.move(0, 1):
            self.score += 1
        else:
            self._lock()

    def hard_drop(self):
        dist = 0
        while self.move(0, 1):
            dist += 1
        self.score += dist * 2
        self._lock()

    def tick(self):
        if not self.move(0, 1):
            self._lock()

    def ghost_y(self):
        p = self.current
        y = p.y
        while self.board.fits(p.cells(y=y + 1)):
            y += 1
        return y

    def _lock(self):
        self.board.lock(self.current)
        cleared = self.board.clear_lines()
        if cleared:
            self.lines += cleared
            self.score += LINE_SCORES[cleared] * self.level
            self.level = self.lines // 10 + 1
        self.current = self.next
        self.next = self._new_piece()
        if not self.board.fits(self.current.cells()):
            self.game_over = True


# ---------------------------------------------------------------- RENDERING

class Renderer:
    OX, OY = 2, 1  # top-left corner of the field

    def __init__(self, stdscr):
        self.scr = stdscr
        self.colors = curses.has_colors()
        if self.colors:
            curses.start_color()
            try:
                curses.use_default_colors()
                bg = -1
            except curses.error:
                bg = curses.COLOR_BLACK
            palette = [curses.COLOR_CYAN, curses.COLOR_YELLOW, curses.COLOR_MAGENTA,
                       curses.COLOR_GREEN, curses.COLOR_RED, curses.COLOR_BLUE,
                       curses.COLOR_WHITE]
            for i, c in enumerate(palette, start=1):
                curses.init_pair(i, curses.COLOR_BLACK, c)   # solid block
            curses.init_pair(GHOST_COLOR, curses.COLOR_WHITE, bg)

    def cell(self, y, x, color):
        if self.colors:
            self.scr.addstr(y, x, "  ", curses.color_pair(color))
        else:
            self.scr.addstr(y, x, "[]")

    def text(self, y, x, s, attr=0):
        self.scr.addstr(y, x, s, attr)

    def draw(self, game):
        scr = self.scr
        scr.erase()
        rows, cols = scr.getmaxyx()
        if rows < MIN_ROWS or cols < MIN_COLS:
            msg = f"Enlarge the window to {MIN_COLS}x{MIN_ROWS} (now {cols}x{rows})"
            scr.addstr(0, 0, msg[: max(0, cols - 1)])
            scr.refresh()
            return

        ox, oy = self.OX, self.OY
        inner = ox + 2  # first column inside the field

        # Main field
        for y in range(HEIGHT):
            self.text(oy + y, ox, "<!")
            self.text(oy + y, inner + WIDTH * 2, "!>")
        self.text(oy + HEIGHT, ox, "<!" + "=" * (WIDTH * 2) + "!>")
        self.text(oy + HEIGHT + 1, inner, "\\/" * WIDTH)

        # Dropped blocks
        for y, row in enumerate(game.board.grid):
            for x, v in enumerate(row):
                if v:
                    self.cell(oy + y, inner + x * 2, v)
                else:
                    self.text(oy + y, inner + x * 2, " .", curses.A_DIM)

        if not game.game_over:
            # Ghost: where the piece will land
            gy = game.ghost_y()
            ghost_attr = (curses.color_pair(GHOST_COLOR) if self.colors else 0) | curses.A_DIM
            for x, y in game.current.cells(y=gy):
                if y >= 0:
                    self.text(oy + y, inner + x * 2, "[]", ghost_attr)
            # Current figure
            for x, y in game.current.cells():
                if y >= 0:
                    self.cell(oy + y, inner + x * 2, game.current.color)

        # Side panel
        px = inner + WIDTH * 2 + 4
        self.text(oy, px, "NEXT:", curses.A_BOLD)
        for r, row in enumerate(game.next.shape):
            for c, filled in enumerate(row):
                if filled:
                    self.cell(oy + 2 + r, px + 2 + c * 2, game.next.color)

        self.text(oy + 6, px, f"Score: {game.score}")
        self.text(oy + 7, px, f"Lines: {game.lines}")
        self.text(oy + 8, px, f"Level: {game.level}")

        help_lines = [
            "← →   move",
            "↑     rotate",
            "↓     soft drop",
            "Space hard drop",
            "P     pause",
            "Q     quit",
        ]
        for i, line in enumerate(help_lines):
            self.text(oy + 11 + i, px, line, curses.A_DIM)

        # Overlays
        mid_y = oy + HEIGHT // 2
        if game.game_over:
            self._center(mid_y - 1, " GAME OVER ", curses.A_BOLD | curses.A_REVERSE)
            self._center(mid_y + 1, " R - restart ")
            self._center(mid_y + 2, " Q - quit    ")
        elif game.paused:
            self._center(mid_y, " PAUSED ", curses.A_BOLD | curses.A_REVERSE)

        scr.refresh()

    def _center(self, y, s, attr=0):
        x = self.OX + 2 + (WIDTH * 2 - len(s)) // 2
        self.text(y, x, s, attr)


# ---------------------------------------------------------------- MAIN LOOP

KEYS_LEFT = {curses.KEY_LEFT, ord("a"), ord("A")}
KEYS_RIGHT = {curses.KEY_RIGHT, ord("d"), ord("D")}
KEYS_DOWN = {curses.KEY_DOWN, ord("s"), ord("S")}
KEYS_ROTATE = {curses.KEY_UP, ord("w"), ord("W")}
KEYS_DROP = {ord(" ")}
KEYS_PAUSE = {ord("p"), ord("P")}
KEYS_RESTART = {ord("r"), ord("R")}
KEYS_QUIT = {ord("q"), ord("Q"), 27}  # 27 = Esc


def main(stdscr):
    curses.curs_set(0)
    stdscr.nodelay(True)   # getch() doesn't wait for key presses
    stdscr.keypad(True)    # report arrow keys as KEY_LEFT, KEY_RIGHT, etc.

    renderer = Renderer(stdscr)
    game = Game()
    last_drop = time.monotonic()

    while True:
        # Process all the presses that have accumulated over the course of a frame.
        while True:
            key = stdscr.getch()
            if key == -1:
                break
            if key in KEYS_QUIT:
                return
            if game.game_over:
                if key in KEYS_RESTART:
                    game = Game()
                    last_drop = time.monotonic()
                continue
            if key in KEYS_PAUSE:
                game.paused = not game.paused
                continue
            if game.paused:
                continue

            if key in KEYS_LEFT:
                game.move(-1, 0)
            elif key in KEYS_RIGHT:
                game.move(1, 0)
            elif key in KEYS_ROTATE:
                game.rotate()
            elif key in KEYS_DOWN:
                game.soft_drop()
                last_drop = time.monotonic()
            elif key in KEYS_DROP:
                game.hard_drop()
                last_drop = time.monotonic()

        # Gravity
        now = time.monotonic()
        if not game.paused and not game.game_over and now - last_drop >= game.drop_interval:
            game.tick()
            last_drop = now

        try:
            renderer.draw(game)
        except curses.error:
            pass  # if window changes during rendering

        time.sleep(0.016)  # ~60 FPS


if __name__ == "__main__":
    locale.setlocale(locale.LC_ALL, "")
    try:
        curses.wrapper(main)
    except KeyboardInterrupt:
        pass