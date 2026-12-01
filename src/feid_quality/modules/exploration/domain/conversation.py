"""`ConversationExploration`: the map of the paths a saved conversation with a bot has taken. Each node is a turn (what the
person said, the option of the bot they took and what the bot answered); an option the bot offered and nobody took is a
branch still pending."""
from __future__ import annotations

import dataclasses
import datetime as dt
import uuid


@dataclasses.dataclass(frozen=True)
class ConversationTurn:
    """One step of a path."""
    message: str
    chosen_option: str | None = None
    bot_reply: str = ''
    options_offered: tuple[str, ...] = ()


@dataclasses.dataclass(frozen=True)
class ConversationNode:
    id: str
    parent_id: str | None           # none: the first turn of a path
    position: int                   # among those of the same parent
    message: str
    chosen_option: str | None = None
    bot_reply: str = ''
    options_offered: tuple[str, ...] = ()
    workflow_id: str | None = None  # the flow whose path ends here


@dataclasses.dataclass(frozen=True)
class ConversationExploration:
    id: str
    project_id: str
    implementation_id: str          # the saved conversation; it has one map
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime
    instructions: str = ''          # what the AI that drives the conversation is after
    data_goals: tuple[str, ...] = ()
    nodes: tuple[ConversationNode, ...] = ()
    revision: int = 1

    def explored(self, path: list[ConversationTurn], workflow_id: str | None = None) -> ConversationExploration:
        """With one more path. A turn already there (same message and option at the same point) stays, with what the bot
        answered now; `workflow_id`: the flow the path was saved as, which ends only where it ends now."""
        nodes = {n.id: n for n in self.nodes}
        parent = None
        for turn in path:
            siblings = [n for n in nodes.values() if n.parent_id == parent]
            found = next((n for n in siblings if (n.message, n.chosen_option) == (turn.message, turn.chosen_option)), None)
            if found is None:
                found = ConversationNode(id=str(uuid.uuid4()), parent_id=parent, position=len(siblings), message=turn.message,
                                         chosen_option=turn.chosen_option)
            nodes[found.id] = dataclasses.replace(found, bot_reply=turn.bot_reply or found.bot_reply,
                                                  options_offered=tuple(turn.options_offered) or found.options_offered)
            parent = found.id
        if workflow_id and parent:
            for node in [n for n in nodes.values() if n.workflow_id == workflow_id]:
                nodes[node.id] = dataclasses.replace(node, workflow_id=None)
            nodes[parent] = dataclasses.replace(nodes[parent], workflow_id=workflow_id)
        return dataclasses.replace(self, nodes=tuple(nodes.values()))

    def paths(self) -> list[list[ConversationNode]]:
        """Each turn, after the one it follows: the turns up to it, itself the last."""
        children: dict[str | None, list[ConversationNode]] = {}
        for node in sorted(self.nodes, key=lambda n: n.position):
            children.setdefault(node.parent_id, []).append(node)
        found, waiting = [], [[n] for n in reversed(children.get(None, []))]
        while waiting:
            path = waiting.pop()
            found.append(path)
            waiting += [[*path, child] for child in reversed(children.get(path[-1].id, []))]
        return found

    def pending(self) -> list[tuple[list[ConversationNode], str]]:
        """(the turns up to the one that offered it, the option) of each branch nobody took."""
        taken = {(n.parent_id, n.chosen_option) for n in self.nodes}
        return [(path, option) for path in self.paths() for option in path[-1].options_offered
                if (path[-1].id, option) not in taken]


def nodes_of_tree(root: dict) -> tuple[ConversationNode, ...]:
    """The nodes of a nested tree (`{message, option, bot_reply, options_offered, suite_id, children}`), as the v1 kept it."""
    found, waiting = [], [(None, root)]
    while waiting:
        parent, tree = waiting.pop(0)
        for position, child in enumerate(tree.get('children') or []):
            node = ConversationNode(id=str(uuid.uuid4()), parent_id=parent, position=position, message=child.get('message') or '',
                                    chosen_option=child.get('option'), bot_reply=child.get('bot_reply') or '',
                                    options_offered=tuple(child.get('options_offered') or ()), workflow_id=child.get('suite_id'))
            found.append(node)
            waiting.append((node.id, child))
    return tuple(found)
