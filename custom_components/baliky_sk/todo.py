from __future__ import annotations

import re

from homeassistant.components.todo import TodoItem, TodoItemStatus, TodoListEntity, TodoListEntityFeature
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from . import dopravcovia as dop
from .const import DOMAIN, DOPRAVCOVIA, SIGNAL, STAVY
from .sensor import zoznam


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([BalikyTodo(hass.data[DOMAIN]), BalikySmsVstup(hass.data[DOMAIN])])


class BalikySmsVstup(TodoListEntity):
    """Vstup na vloženie SMS (bez limitu 255 znakov). Položky sa nikdy neukladajú – text sa hneď spracuje."""
    _attr_name = "Balíky SMS"
    _attr_unique_id = f"{DOMAIN}_sms_vstup"
    _attr_icon = "mdi:message-text"
    _attr_should_poll = False
    _attr_supported_features = TodoListEntityFeature.CREATE_TODO_ITEM

    def __init__(self, m):
        self.m = m
        self._posledne: list[TodoItem] = []

    @property
    def todo_items(self):
        return self._posledne

    async def async_create_todo_item(self, item: TodoItem):
        text = " ".join(x for x in (item.summary, item.description) if x)
        vysledok = await self.m.spracuj_text(text, "vložené", None, potvrdit=False)
        if not vysledok:
            vysledok = ["❓ V texte som nenašiel číslo zásielky ani PIN."]
        self._posledne = [TodoItem(uid=f"v{i}", summary=v, status=TodoItemStatus.COMPLETED)
                          for i, v in enumerate(vysledok)]
        self.async_write_ha_state()


class BalikyTodo(TodoListEntity):
    _attr_name = "Balíky"
    _attr_unique_id = f"{DOMAIN}_zoznam"
    _attr_icon = "mdi:package-variant-closed"
    _attr_should_poll = False
    _attr_supported_features = (
        TodoListEntityFeature.CREATE_TODO_ITEM
        | TodoListEntityFeature.UPDATE_TODO_ITEM
        | TodoListEntityFeature.DELETE_TODO_ITEM
        | TodoListEntityFeature.SET_DESCRIPTION_ON_ITEM
    )

    def __init__(self, m):
        self.m = m

    async def async_added_to_hass(self):
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL, self._upd))

    @callback
    def _upd(self):
        self.async_write_ha_state()

    @property
    def todo_items(self):
        items = []
        for b in zoznam(self.m):
            casti = [b["stav_nazov"]]
            if b["miesto"]:
                casti.append(b["miesto"])
            if b["stav_text"] and b["stav_text"] != b["stav_nazov"]:
                casti.append(b["stav_text"])
            if b["ulozene_do"]:
                casti.append(f"uložené do {b['ulozene_do'][:10]}")
            casti.append(f"{b['dopravca']} {b['cislo'] if not b['cislo'].startswith('M') else ''}".strip())
            items.append(TodoItem(
                uid=b["cislo"],
                summary=b["nazov"],
                description=" · ".join(casti),
                status=TodoItemStatus.COMPLETED if b["prevzate"] else TodoItemStatus.NEEDS_ACTION,
            ))
        return items

    async def async_create_todo_item(self, item: TodoItem):
        text = item.summary or ""
        cislo = ""
        for rx in (dop.RE_PACKETA, dop.RE_UPU, re.compile(r"\b\d{11,14}\b"), re.compile(r"\b[A-Z0-9]{8,30}\b")):
            mm = rx.search(text.upper())
            if mm and any(ch.isdigit() for ch in mm.group(0)):
                cislo = mm.group(0)
                text = (text[: mm.start()] + text[mm.end():]).strip(" -–·,")
                break
        await self.m.pridat(cislo, nazov=text, miesto=item.description or "")

    async def async_update_todo_item(self, item: TodoItem):
        b = self.m.baliky.get(item.uid)
        if not b:
            return
        if item.summary and item.summary != (b.get("nazov") or b["cislo"]):
            b["nazov"] = item.summary
        self.m.prevzate(item.uid, item.status == TodoItemStatus.COMPLETED)

    async def async_delete_todo_items(self, uids: list[str]):
        for u in uids:
            self.m.odstranit(u)
