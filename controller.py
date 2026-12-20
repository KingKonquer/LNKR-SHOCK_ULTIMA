import logging
import os
import time
from collections.abc import Callable

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
# keep reading the controller while a game (not this launcher) has window focus,
# so the Home button can pause that game
os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")
import pygame
from pygame._sdl2 import controller as sdl_controller

logger = logging.getLogger(__name__)

DEFAULT_BINDINGS = {
    "select": "a",
    "back": "b",
    "previous-page": "leftshoulder",
    "next-page": "rightshoulder",
    "more": "x",
    "favorite": "y",
    "play": "start",
}

# The Home (Guide / PS) button is fixed. It only ever sends "home", which the launcher
# uses to pause the running game, or resume it if it is already paused. It can't be bound to anything else, and nothing else
# can be bound to it.
HOME_BUTTON = "guide"


def find_binding_conflict(bindings: dict[str, str]) -> str | None:
    """A message describing two actions sharing one button (or using Home), else None."""
    seen: dict[str, str] = {}
    for action, button in bindings.items():
        if button == HOME_BUTTON:
            return f"The Home button is reserved for pausing your game ({action})."
        if button in seen:
            return f"“{seen[button]}” and “{action}” are set to the same button."
        seen[button] = action
    return None


def sanitize_bindings(bindings: dict[str, str] | None) -> dict[str, str]:
    """Saved bindings, or the defaults if they clash or try to use Home."""
    merged = dict(DEFAULT_BINDINGS)
    if bindings:
        merged.update({k: v for k, v in bindings.items() if k in DEFAULT_BINDINGS and v})
    return merged if find_binding_conflict(merged) is None else dict(DEFAULT_BINDINGS)

SDL_BUTTONS = {
    "a": pygame.CONTROLLER_BUTTON_A,
    "b": pygame.CONTROLLER_BUTTON_B,
    "x": pygame.CONTROLLER_BUTTON_X,
    "y": pygame.CONTROLLER_BUTTON_Y,
    "back": pygame.CONTROLLER_BUTTON_BACK,
    "guide": pygame.CONTROLLER_BUTTON_GUIDE,
    "start": pygame.CONTROLLER_BUTTON_START,
    "leftshoulder": pygame.CONTROLLER_BUTTON_LEFTSHOULDER,
    "rightshoulder": pygame.CONTROLLER_BUTTON_RIGHTSHOULDER,
}


# extra buttons only the controller test view looks at (never used for bindings)
LIVE_BUTTONS = {
    "dpup": pygame.CONTROLLER_BUTTON_DPAD_UP,
    "dpdown": pygame.CONTROLLER_BUTTON_DPAD_DOWN,
    "dpleft": pygame.CONTROLLER_BUTTON_DPAD_LEFT,
    "dpright": pygame.CONTROLLER_BUTTON_DPAD_RIGHT,
    "leftstick": pygame.CONTROLLER_BUTTON_LEFTSTICK,
    "rightstick": pygame.CONTROLLER_BUTTON_RIGHTSTICK,
}


class _Pad:
    """One connected controller and its own button / stick state."""

    def __init__(self, index: int, joystick, game_controller, key: str) -> None:
        self.index = index
        self.joystick = joystick
        self.game_controller = game_controller
        self.key = key
        self.pressed: set[str] = set()
        self.last_direction = ""
        self.last_direction_at = 0.0

    @property
    def name(self) -> str:
        try:
            return str(self.joystick.get_name())
        except pygame.error:
            return "Controller"


class ControllerInput:
    """Reads every connected controller. Any of them can drive the menus (or just the one
    chosen with ``set_players``), and the Home button works from all of them."""

    def __init__(
        self,
        dispatch: Callable[[str], None],
        *,
        deadzone: float = 0.25,
        repeat_interval_ms: int = 180,
        bindings: dict[str, str] | None = None,
    ) -> None:
        self.dispatch = dispatch
        self.pads: list[_Pad] = []
        self._count = -1  # number of controllers last seen; a change rebuilds ``pads``
        self._order: list[str] = []  # saved player order (controller keys)
        self.menu_player: int | None = None  # None: any controller; 1..n: that player only
        # While set, every new button press goes to capture(key, button) and nothing else
        # (menus, Home) reacts. Used by "Change order".
        self.capture: Callable[[str, str], None] | None = None
        self.deadzone = 0.25
        self.repeat_interval = 0.18
        self.bindings = dict(DEFAULT_BINDINGS)
        self.set_configuration(
            deadzone=deadzone,
            repeat_interval_ms=repeat_interval_ms,
            bindings=sanitize_bindings(bindings),
        )
        self.available = True
        try:
            pygame.display.init()
            pygame.joystick.init()
            sdl_controller.init()
        except pygame.error as error:
            self.available = False
            logger.warning("Controller input is unavailable: %s", error)

    # -- configuration ------------------------------------------------------------------

    def set_configuration(
        self,
        *,
        deadzone: float,
        repeat_interval_ms: int,
        bindings: dict[str, str] | None = None,
    ) -> None:
        if not 0.1 <= deadzone <= 0.9:
            raise ValueError("Controller deadzone must be between 0.10 and 0.90.")
        if not 60 <= repeat_interval_ms <= 600:
            raise ValueError("Controller repeat interval must be between 60 and 600 ms.")
        self.deadzone = deadzone
        self.repeat_interval = repeat_interval_ms / 1000
        merged = dict(DEFAULT_BINDINGS)
        if bindings:
            merged.update(
                {key: value for key, value in bindings.items() if key in DEFAULT_BINDINGS}
            )
        conflict = find_binding_conflict(merged)
        if conflict:
            raise ValueError(conflict)
        self.bindings = merged
        for pad in self.pads:
            pad.pressed.clear()
            pad.last_direction = ""

    def set_players(self, order: list[str], menu_player: int | None = None) -> None:
        """Player order (controller keys, player 1 first) and which player drives the menus."""
        self._order = [key for key in order if key]
        self.menu_player = menu_player if menu_player and menu_player > 0 else None
        self._sort_pads()

    def _sort_pads(self) -> None:
        rank = {key: position for position, key in enumerate(self._order)}
        self.pads.sort(key=lambda pad: (rank.get(pad.key, len(rank) + pad.index), pad.index))

    # -- what is connected --------------------------------------------------------------

    @property
    def joystick(self):
        """The player 1 controller (or None), for code that only cares whether one exists."""
        return self.pads[0].joystick if self.pads else None

    def player_keys(self) -> list[str]:
        return [pad.key for pad in self.pads]

    def player_indices(self) -> list[int]:
        """Device numbers in player order, for emulators that pick controllers by number."""
        return [pad.index for pad in self.pads]

    def player_indices_first(self, key: str) -> list[int]:
        """Device numbers in player order, with the controller ``key`` moved to player 1."""
        pads = sorted(self.pads, key=lambda pad: 0 if pad.key == key else 1)
        return [pad.index for pad in pads]

    def pad_info(self) -> list[dict]:
        return [
            {
                "key": pad.key,
                "name": pad.name,
                "player": position + 1,
                "mapped": pad.game_controller is not None,
                "power": self._power(pad),
            }
            for position, pad in enumerate(self.pads)
        ]

    @staticmethod
    def _power(pad: _Pad) -> str:
        try:
            level = str(pad.joystick.get_power_level())
        except (AttributeError, pygame.error):
            return "unknown"
        return level.lower()

    def rescan(self) -> None:
        """Look for controllers again right away."""
        self._count = -1

    def pad_live(self, key: str) -> dict | None:
        """What one controller is doing right now: pressed buttons and stick positions."""
        for pad in self.pads:
            if pad.key != key:
                continue
            buttons = set(pad.pressed)
            lx = ly = rx = ry = 0.0
            try:
                controller = pad.game_controller
                if controller is not None:
                    for name, const in LIVE_BUTTONS.items():
                        if controller.get_button(const):
                            buttons.add(name)
                    lx = self._controller_axis(pad, pygame.CONTROLLER_AXIS_LEFTX)
                    ly = self._controller_axis(pad, pygame.CONTROLLER_AXIS_LEFTY)
                    rx = self._controller_axis(pad, pygame.CONTROLLER_AXIS_RIGHTX)
                    ry = self._controller_axis(pad, pygame.CONTROLLER_AXIS_RIGHTY)
                else:
                    joystick = pad.joystick
                    axes = joystick.get_numaxes()
                    lx = joystick.get_axis(0) if axes > 0 else 0.0
                    ly = joystick.get_axis(1) if axes > 1 else 0.0
                    rx = joystick.get_axis(2) if axes > 2 else 0.0
                    ry = joystick.get_axis(3) if axes > 3 else 0.0
                    if joystick.get_numhats():
                        hat_x, hat_y = joystick.get_hat(0)
                        if hat_x:
                            buttons.add("dpright" if hat_x > 0 else "dpleft")
                        if hat_y:
                            buttons.add("dpup" if hat_y > 0 else "dpdown")
            except pygame.error:
                pass
            return {"buttons": buttons, "lx": lx, "ly": ly, "rx": rx, "ry": ry}
        return None

    def identify(self, key: str) -> bool:
        """Rumble one controller briefly so you can tell which one it is."""
        for pad in self.pads:
            if pad.key == key:
                try:
                    pad.joystick.rumble(0.7, 0.7, 400)
                    return True
                except (AttributeError, pygame.error):
                    return False
        return False

    # -- polling ------------------------------------------------------------------------

    def poll(self) -> None:
        if not self.available:
            return
        try:
            pygame.event.pump()
        except pygame.error as error:
            self.available = False
            logger.warning("Controller polling stopped: %s", error)
            return
        count = pygame.joystick.get_count()
        if count != self._count or any(not self._alive(pad) for pad in self.pads):
            self._rebuild(count)
        if not self.pads:
            return
        try:
            sdl_controller.update()
            menu = self._menu_pad()
            for pad in list(self.pads):
                drives_menu = menu is None or pad is menu
                if drives_menu and self.capture is None:
                    self._poll_direction(pad)
                self._poll_buttons(pad, drives_menu)
        except pygame.error as error:
            logger.warning("Controller disconnected: %s", error)
            self._close_pads()
            self._count = -1

    @staticmethod
    def _alive(pad: _Pad) -> bool:
        try:
            return bool(pad.joystick.get_init())
        except pygame.error:
            return False

    def _menu_pad(self) -> _Pad | None:
        if self.menu_player is not None and self.menu_player <= len(self.pads):
            return self.pads[self.menu_player - 1]
        return None  # "any", or the chosen controller isn't connected right now

    def _close_pads(self) -> None:
        for pad in self.pads:
            try:
                if pad.game_controller is not None and pad.game_controller.get_init():
                    pad.game_controller.quit()
                if pad.joystick.get_init():
                    pad.joystick.quit()
            except pygame.error:
                pass
        self.pads = []

    def _rebuild(self, count: int) -> None:
        self._close_pads()
        seen: dict[str, int] = {}
        for index in range(count):
            try:
                joystick = pygame.joystick.Joystick(index)
                joystick.init()
                game_controller = None
                if sdl_controller.is_controller(index):
                    game_controller = sdl_controller.Controller.from_joystick(joystick)
                    game_controller.init()
            except pygame.error as error:
                logger.warning("Couldn't open controller %s: %s", index, error)
                continue
            try:
                ident = str(joystick.get_guid())
            except (AttributeError, pygame.error):
                ident = str(joystick.get_name())
            seen[ident] = seen.get(ident, 0) + 1  # two identical pads get different keys
            self.pads.append(_Pad(index, joystick, game_controller, f"{ident}:{seen[ident]}"))
            logger.info("Controller connected: %s", joystick.get_name())
        self._count = count
        self._sort_pads()

    def _poll_direction(self, pad: _Pad) -> None:
        joystick, controller = pad.joystick, pad.game_controller
        direction = ""
        if controller is not None:
            dpad = (
                ("up", pygame.CONTROLLER_BUTTON_DPAD_UP),
                ("down", pygame.CONTROLLER_BUTTON_DPAD_DOWN),
                ("left", pygame.CONTROLLER_BUTTON_DPAD_LEFT),
                ("right", pygame.CONTROLLER_BUTTON_DPAD_RIGHT),
            )
            direction = next(
                (value for value, button in dpad if controller.get_button(button)), ""
            )
            if not direction:
                direction = self._axis_direction(
                    self._controller_axis(pad, pygame.CONTROLLER_AXIS_LEFTX),
                    self._controller_axis(pad, pygame.CONTROLLER_AXIS_LEFTY),
                )
            if not direction:
                direction = self._axis_direction(
                    self._controller_axis(pad, pygame.CONTROLLER_AXIS_RIGHTX),
                    self._controller_axis(pad, pygame.CONTROLLER_AXIS_RIGHTY),
                )
        elif joystick.get_numhats():
            x, y = joystick.get_hat(0)
            if x:
                direction = "right" if x > 0 else "left"
            elif y:
                direction = "up" if y > 0 else "down"
        if not direction and controller is None and joystick.get_numaxes() >= 2:
            direction = self._axis_direction(joystick.get_axis(0), joystick.get_axis(1))
            if not direction and joystick.get_numaxes() >= 4:
                direction = self._axis_direction(joystick.get_axis(2), joystick.get_axis(3))

        now = time.monotonic()
        if not direction:
            pad.last_direction = ""
            return
        if direction != pad.last_direction or now - pad.last_direction_at >= self.repeat_interval:
            pad.last_direction = direction
            pad.last_direction_at = now
            self.dispatch(direction)

    def _axis_direction(self, x: float, y: float) -> str:
        if abs(x) > self.deadzone and abs(x) > abs(y):
            return "right" if x > 0 else "left"
        if abs(y) > self.deadzone:
            return "down" if y > 0 else "up"
        return ""

    @staticmethod
    def _controller_axis(pad: _Pad, axis: int) -> float:
        value = pad.game_controller.get_axis(axis)
        return value / 32767.0 if abs(value) > 1 else value

    def _poll_buttons(self, pad: _Pad, drives_menu: bool = True) -> None:
        joystick, controller = pad.joystick, pad.game_controller
        if controller is not None:
            current = {
                name for name, button in SDL_BUTTONS.items() if controller.get_button(button)
            }
            # Only SDL's own button names here. Raw button numbers are NOT guessed into
            # names for a recognised controller: their order differs per controller, and
            # guessing made one press (e.g. Start) count as Home and Play at once.
            current.update(self._generic_button_tokens(joystick, aliases=False))
            if self._controller_axis(pad, pygame.CONTROLLER_AXIS_TRIGGERLEFT) > self.deadzone:
                current.add("lefttrigger")
            if self._controller_axis(pad, pygame.CONTROLLER_AXIS_TRIGGERRIGHT) > self.deadzone:
                current.add("righttrigger")
        else:
            current = self._generic_button_tokens(joystick, aliases=True)
            if joystick.get_numaxes() >= 6:
                if joystick.get_axis(4) > self.deadzone:
                    current.add("lefttrigger")
                if joystick.get_axis(5) > self.deadzone:
                    current.add("righttrigger")
        if self.capture is not None:
            fresh = current - pad.pressed
            pad.pressed = current
            if fresh:
                try:
                    self.capture(pad.key, sorted(fresh)[0])
                except Exception:  # never let a UI mistake stop controller polling
                    logger.exception("Controller capture failed")
                    self.capture = None
            return
        fired = (
            [
                action
                for action in ("select", "back", "previous-page", "next-page", "more", "favorite", "play")
                if self.bindings[action] in current and self.bindings[action] not in pad.pressed
            ]
            if drives_menu
            else []
        )
        # Home is only ever the real Guide button, from any controller, and it sends
        # nothing but "home"
        if HOME_BUTTON in current and HOME_BUTTON not in pad.pressed:
            fired = ["home"]  # a press of Home never also counts as another button
        # Record the pressed buttons BEFORE dispatching. A dispatch can open a dialog
        # whose event loop keeps polling; if the buttons were recorded afterwards, the
        # still-held button would fire again inside that dialog (e.g. X instantly
        # closing the menu it just opened).
        pad.pressed = current
        for action in fired:
            self.dispatch(action)

    @staticmethod
    def _generic_button_tokens(joystick, *, aliases: bool) -> set[str]:
        """Raw button numbers ("button-N"). With ``aliases`` (controllers Windows doesn't
        recognise) the common first buttons also get names. Never Home: its position is
        unknowable on an unrecognised controller."""
        tokens: set[str] = set()
        names = {
            0: "a",
            1: "b",
            2: "x",
            3: "y",
            4: "leftshoulder",
            5: "rightshoulder",
            7: "start",
        }
        for index in range(joystick.get_numbuttons()):
            if joystick.get_button(index):
                tokens.add(f"button-{index}")
                if aliases and index in names:
                    tokens.add(names[index])
        return tokens

    def close(self) -> None:
        self._close_pads()
        if sdl_controller.get_init():
            sdl_controller.quit()
        pygame.joystick.quit()
        pygame.display.quit()
