"""
states/game_states.py
---------------------
Isolated aiogram StatesGroups for Wordyan, Abacus, and Admin stat editors.
Keeping them in separate classes guarantees FSM states never cross over.
"""

from aiogram.fsm.state import State, StatesGroup


class WordyanStates(StatesGroup):
    """FSM states exclusively for Wordyan (word-guessing)."""
    selecting_length = State()
    playing = State()


class AbacusStates(StatesGroup):
    """FSM states exclusively for Abacus (speed math)."""
    choosing_mode = State()
    playing_classic = State()
    in_room = State()


class AdminSetStatStates(StatesGroup):
    """FSM states for the admin interactive /setstats dashboard and wizards."""
    waiting_single_value = State()
    wizard_step = State()


class AdminSetChainStatStates(StatesGroup):
    """FSM states for the admin interactive /setchainstats dashboard and wizard."""
    waiting_single_value = State()
    wizard_step = State()
