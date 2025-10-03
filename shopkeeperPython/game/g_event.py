import math
import random
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

try:
    from .character import Character
    from .item import Item
except ImportError:
    print("EventManager: Running g_event.py directly, Character/Item might not be fully available for EventManager testing.")

    class Character:  # type: ignore
        pass

    class Item:  # type: ignore
        pass


@dataclass
class SkillCheckOption:
    """Represents a single approach a player can take when resolving an event."""

    prompt: str
    skill: str
    base_dc: int
    dc_scaling: float = 1.0
    success: Dict[str, Any] = field(default_factory=dict)
    failure: Dict[str, Any] = field(default_factory=dict)
    allow_without_item: bool = True
    required_item_name: Optional[str] = None
    required_item_quantity: int = 1
    item_advantage: Optional[Dict[str, Any]] = None


class Event:
    def __init__(
        self,
        name: str,
        description: str,
        outcomes: Optional[dict] = None,
        skill_check: Optional[dict] = None,
        effects: Optional[dict] = None,
        duration: int = 0,
        event_type: str = "generic",
        is_active: bool = False,
        options: Optional[List[SkillCheckOption]] = None,
        min_level: int = 1,
        max_level: Optional[int] = None,
        weight: int = 1,
    ):
        self.name = name
        self.description = description
        self.skill_check = skill_check
        # "outcomes" is retained for backwards compatibility with simple events.
        self.outcomes = outcomes or {}
        self.effects = effects if effects else {}
        self.duration = duration
        self.event_type = event_type
        self.is_active = is_active
        self.options: List[SkillCheckOption] = options or []
        self.min_level = min_level
        self.max_level = max_level
        self.weight = max(1, weight)


    def __repr__(self):
        return (
            f"Event(name='{self.name}', description='{self.description[:50]}...', "
            f"options={len(self.options)}, skill_check={self.skill_check is not None})"
        )

    @staticmethod
    def from_dict(data: dict) -> 'Event':
        direct_effects = data.get("effects")
        outcomes = data.get("outcomes")

        if direct_effects and not outcomes:
            outcomes = {
                "success": {"message": data.get("description", "Event occurred."), "effects": direct_effects},
            }
        elif not outcomes:
            outcomes = {
                "success": {"message": "Event succeeded by default.", "effects": {}},
                "failure": {"message": "Event failed by default.", "effects": {}},
            }

        option_dicts = data.get("options", []) or []
        parsed_options: List[SkillCheckOption] = []
        for option in option_dicts:
            parsed_options.append(
                SkillCheckOption(
                    prompt=option.get("prompt", "Attempt something."),
                    skill=option.get("skill", "Perception"),
                    base_dc=option.get("base_dc", 10),
                    dc_scaling=option.get("dc_scaling", 1.0),
                    success=option.get("success", {}),
                    failure=option.get("failure", {}),
                    allow_without_item=option.get("allow_without_item", True),
                    required_item_name=option.get("required_item_name"),
                    required_item_quantity=option.get("required_item_quantity", 1),
                    item_advantage=option.get("item_advantage"),
                )
            )

        return Event(
            name=data.get("name", "Unnamed Event"),
            description=data.get("description", ""),
            outcomes=outcomes,
            skill_check=data.get("skill_check"),
            duration=data.get("duration", 0),
            event_type=data.get("event_type", "generic"),
            is_active=data.get("is_active", False),
            options=parsed_options,
            min_level=data.get("min_level", 1),
            max_level=data.get("max_level"),
            weight=data.get("weight", 1),
        )


class EventManager:
    def __init__(self, character: Character, game_manager): # Added game_manager
        self.character = character
        self.game_manager = game_manager # Store game_manager instance

    def trigger_random_event(self, possible_events: List[Event]) -> Optional[str]:
        if not possible_events:
            print("No possible events to trigger.")
            return None

        eligible_events = [
            event
            for event in possible_events
            if self._is_event_available_for_character(event)
        ]

        if not eligible_events:
            print("No events suitable for your current level are available right now.")
            return None

        weights = [event.weight for event in eligible_events]
        selected_event = random.choices(eligible_events, weights=weights, k=1)[0]
        print(f"\n--- Event Triggered: {selected_event.name} ---")
        self.resolve_event(selected_event)
        return selected_event.name

    def resolve_event(self, event_instance: Event):
        print(f"Description: {event_instance.description}")

        if event_instance.options:
            chosen_option = self._prompt_for_option(event_instance)
            if not chosen_option:
                return
            self._execute_option(event_instance, chosen_option)
            return

        # Fallback for legacy single-outcome events
        outcome_key = "success"
        if event_instance.skill_check:
            skill = event_instance.skill_check["skill"]
            dc = event_instance.skill_check["dc"]
            if hasattr(self.character, "perform_skill_check"):
                self._simulate_roll_animation()
                check_successful = self.character.perform_skill_check(skill_name=skill, dc=dc)
                if not check_successful:
                    outcome_key = "failure"
            else:
                print(
                    "Error: Character object does not have 'perform_skill_check' method."
                )
                if "failure" in event_instance.outcomes:
                    outcome_key = "failure"
                else:
                    print(
                        f"Warning: Skill check required for '{event_instance.name}' but method unavailable. "
                        "Defaulting to 'success' outcome."
                    )

        chosen_outcome = event_instance.outcomes.get(outcome_key)
        if not chosen_outcome:
            print(
                f"Error: Outcome '{outcome_key}' not defined for event '{event_instance.name}'."
            )
            return

        self._handle_outcome(event_instance, chosen_outcome, outcome_key)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _is_event_available_for_character(self, event: Event) -> bool:
        character_level = getattr(self.character, "level", 1)
        if event.min_level and character_level < event.min_level:
            return False
        if event.max_level and character_level > event.max_level:
            return False
        return True

    def _calculate_option_dc(self, option: SkillCheckOption) -> int:
        character_level = max(1, getattr(self.character, "level", 1))
        scaling_levels = max(0, character_level - 1)
        scaled_dc = option.base_dc + math.floor(option.dc_scaling * scaling_levels)
        return max(5, scaled_dc)

    def _character_has_item(self, item_name: str, quantity: int = 1) -> tuple[bool, List[Item]]:
        if not item_name or not hasattr(self.character, "inventory"):
            return False, []

        total = 0
        items_found: List[Item] = []
        for item in self.character.inventory:
            if getattr(item, "name", None) == item_name:
                qty = getattr(item, "quantity", 1)
                total += qty
                items_found.append(item)
                if total >= quantity:
                    return True, items_found
        return False, items_found

    def _consume_item(self, item_name: str, quantity: int = 1) -> bool:
        if not hasattr(self.character, "inventory"):
            return False

        removed = 0
        for item in list(self.character.inventory):
            if getattr(item, "name", None) != item_name:
                continue

            item_quantity = getattr(item, "quantity", 1)
            remove_now = min(item_quantity, quantity - removed)

            if item_quantity > remove_now:
                setattr(item, "quantity", item_quantity - remove_now)
                removed += remove_now
            else:
                if hasattr(self.character, "remove_specific_item_from_inventory"):
                    self.character.remove_specific_item_from_inventory(item)
                else:
                    self.character.inventory.remove(item)
                removed += item_quantity

            if removed >= quantity:
                break

        return removed >= quantity

    def _prompt_for_option(self, event_instance: Event) -> Optional[SkillCheckOption]:
        available_entries = []
        for option in event_instance.options:
            has_requirement = True
            requirement_reason = ""
            if option.required_item_name:
                has_requirement, _ = self._character_has_item(
                    option.required_item_name, option.required_item_quantity
                )
                if not has_requirement and not option.allow_without_item:
                    requirement_reason = (
                        f"Requires {option.required_item_quantity}x {option.required_item_name}."
                    )

            available_entries.append((option, has_requirement, requirement_reason))

        usable_options = [entry for entry in available_entries if entry[1] or entry[0].allow_without_item]
        if not usable_options:
            print("You do not currently have a way to engage with this event.")
            return None

        while True:
            print("Choose how to respond:")
            for idx, (option, requirement_met, requirement_reason) in enumerate(available_entries, start=1):
                dc_value = self._calculate_option_dc(option)
                option_text = f"{idx}. {option.prompt} ({option.skill.upper()} DC {dc_value})"

                item_advantage_msg = ""
                advantage = option.item_advantage or {}
                item_name = advantage.get("item_name")
                if item_name:
                    has_item, _ = self._character_has_item(
                        item_name, advantage.get("quantity", 1)
                    )
                    if has_item:
                        bonus_desc = advantage.get(
                            "description",
                            f"Use {item_name} for a bonus.",
                        )
                        item_advantage_msg = f" [Item: {bonus_desc}]"
                    else:
                        item_advantage_msg = f" [Item bonus requires {item_name}]"

                if not requirement_met and not option.allow_without_item:
                    option_text += f" - UNAVAILABLE ({requirement_reason})"

                print(option_text + item_advantage_msg)

            choice = input("Enter the number of your choice: ").strip()
            if not choice.isdigit():
                print("Please enter a valid number.")
                continue

            index = int(choice) - 1
            if index < 0 or index >= len(available_entries):
                print("Choice out of range. Try again.")
                continue

            option, requirement_met, _ = available_entries[index]
            if not requirement_met and not option.allow_without_item:
                print("You cannot choose that option right now.")
                continue

            return option

    def _execute_option(self, event_instance: Event, option: SkillCheckOption):
        dc = self._calculate_option_dc(option)
        advantage_details = option.item_advantage or {}
        advantage_used = False
        advantage_consumes = False
        advantage_item_name = advantage_details.get("item_name")
        advantage_quantity = advantage_details.get("quantity", 1)
        advantage_success_override = None
        advantage_failure_override = None

        if advantage_item_name:
            has_item, _ = self._character_has_item(advantage_item_name, advantage_quantity)
            if has_item:
                prompt_text = advantage_details.get(
                    "prompt",
                    f"Use {advantage_item_name} to improve your odds? (y/n): ",
                )
                description = advantage_details.get("description")
                if description:
                    print(description)
                use_answer = input(prompt_text).strip().lower()
                if use_answer in ("y", "yes"):
                    advantage_used = True
                    dc_modifier = advantage_details.get("dc_modifier")
                    if isinstance(dc_modifier, (int, float)):
                        dc = max(5, int(round(dc + dc_modifier)))
                    advantage_consumes = advantage_details.get("consumes_item", False)
                    advantage_success_override = advantage_details.get("success_override")
                    advantage_failure_override = advantage_details.get("failure_override")

                    if advantage_details.get("auto_success"):
                        if advantage_consumes:
                            consumed = self._consume_item(
                                advantage_item_name, advantage_quantity
                            )
                            if not consumed:
                                print(
                                    f"  Failed to consume {advantage_item_name}, proceeding with normal roll."
                                )
                        success_payload = advantage_success_override or option.success
                        self._handle_outcome(
                            event_instance,
                            success_payload,
                            outcome_key="success",
                            additional_context={
                                "option": option.prompt,
                                "used_item": advantage_item_name,
                                "auto_success": True,
                            },
                        )
                        return

        self._simulate_roll_animation()
        if hasattr(self.character, "perform_skill_check"):
            check_successful = self.character.perform_skill_check(
                skill_name=option.skill,
                dc=dc,
            )
        else:
            print(
                f"Error: Character object does not have 'perform_skill_check'. Automatically failing the check."
            )
            check_successful = False

        if advantage_used and advantage_consumes and check_successful:
            self._consume_item(advantage_item_name, advantage_quantity)

        if check_successful:
            outcome_payload = advantage_success_override or option.success
            self._handle_outcome(
                event_instance,
                outcome_payload,
                outcome_key="success",
                additional_context={
                    "option": option.prompt,
                    "used_item": advantage_item_name if advantage_used else None,
                    "dc": dc,
                },
            )
        else:
            outcome_payload = advantage_failure_override or option.failure
            if advantage_used and advantage_consumes:
                self._consume_item(advantage_item_name, advantage_quantity)
            self._handle_outcome(
                event_instance,
                outcome_payload,
                outcome_key="failure",
                additional_context={
                    "option": option.prompt,
                    "used_item": advantage_item_name if advantage_used else None,
                    "dc": dc,
                },
            )

    def _simulate_roll_animation(self):
        frames = [random.randint(1, 20) for _ in range(6)]
        frames.append(random.randint(1, 20))
        for value in frames:
            print(f"Rolling d20... [{value:2d}]", end="\r")
            time.sleep(0.15)
        print(" " * 25, end="\r")

    def _handle_outcome(
        self,
        event_instance: Event,
        outcome_payload: Dict[str, Any],
        outcome_key: str,
        additional_context: Optional[Dict[str, Any]] = None,
    ):
        if not outcome_payload:
            print("Outcome data missing. Nothing happens.")
            return

        message = outcome_payload.get("message", "The event resolves.")
        print(f"Outcome: {message}")

        xp_change = 0
        # Legacy support
        if "xp_reward" in outcome_payload:
            xp_change += outcome_payload["xp_reward"]
        if "xp_penalty" in outcome_payload:
            xp_change -= outcome_payload["xp_penalty"]

        effects = outcome_payload.get("effects", {})
        if "character_xp_gain" in effects:
            xp_change += effects["character_xp_gain"]
        if "character_xp_loss" in effects:
            xp_change -= effects["character_xp_loss"]

        if xp_change and hasattr(self.character, "award_xp"):
            self.character.award_xp(xp_change)
        elif xp_change:
            print(
                f"  Error: Character has no 'award_xp' method for XP change of {xp_change}."
            )

        gold_change = effects.get("gold_change")
        if gold_change and hasattr(self.character, "gold"):
            self.character.gold = max(0, self.character.gold + gold_change)
            verb = "Gained" if gold_change > 0 else "Lost"
            print(f"  {verb} {abs(gold_change)} gold. Current Gold: {self.character.gold}")

        if "item_reward" in effects:
            self._grant_item_reward(effects["item_reward"])
        if "item_rewards" in effects:
            for reward in effects["item_rewards"]:
                self._grant_item_reward(reward)

        consequence = effects.get("consequence")
        if consequence:
            self._apply_consequence(consequence)

        if self.game_manager and hasattr(self.game_manager, "add_journal_entry"):
            journal_details = {
                "event_name": event_instance.name,
                "option_chosen": additional_context.get("option") if additional_context else None,
                "used_item": additional_context.get("used_item") if additional_context else None,
                "outcome_payload": outcome_payload,
            }
            self.game_manager.add_journal_entry(
                action_type="Game Event",
                summary=f"Event: {event_instance.name}",
                details=journal_details,
                outcome=message,
            )
        else:
            print(
                "EventManager: GameManager reference not available or add_journal_entry method missing."
            )

    def _grant_item_reward(self, item_details: Any):
        if not hasattr(self.character, "add_item_to_inventory"):
            print("  Error: Character cannot receive items right now.")
            return

        if isinstance(item_details, dict):
            item_name = item_details.get("name", "Mysterious Trinket")
            quantity = item_details.get("quantity", 1)
            description = item_details.get("description", "An event reward.")
            base_value = item_details.get("base_value", 0)
            item_type = item_details.get("item_type", "misc")
            quality = item_details.get("quality", "Common")
            effects = item_details.get("effects", {})
            is_consumable = item_details.get("is_consumable", False)

            try:
                reward_item = Item(
                    name=item_name,
                    description=description,
                    base_value=base_value,
                    item_type=item_type,
                    quality=quality,
                    effects=effects,
                    is_consumable=is_consumable,
                )
                setattr(reward_item, "quantity", quantity)
                self.character.add_item_to_inventory(reward_item)
                print(
                    f"  Obtained {quantity}x {item_name}. Added to inventory."
                )
            except Exception as exc:
                print(f"  Error creating reward item '{item_name}': {exc}")
        elif isinstance(item_details, list):
            for detail in item_details:
                self._grant_item_reward(detail)
        else:
            print("  Unexpected item reward structure. Skipping.")

    def _apply_consequence(self, consequence: Dict[str, Any]):
        consequence_type = consequence.get("type")
        value = consequence.get("value")
        message = consequence.get("message")
        if message:
            print(f"  {message}")

        if consequence_type == "lose_gold" and hasattr(self.character, "gold"):
            amount = int(value or 0)
            self.character.gold = max(0, self.character.gold - amount)
            print(
                f"  Lost {amount} gold. Current Gold: {self.character.gold}"
            )
        elif consequence_type == "lose_item_value":
            print(
                f"  Lost an item valued around {value}. (Specific removal not implemented.)"
            )
        elif consequence_type == "steal_shop_item":
            self._handle_shop_item_theft()
        elif consequence_type == "lose_inventory_item":
            target_name = consequence.get("item_name")
            if target_name:
                removed = self._consume_item(target_name, consequence.get("quantity", 1))
                if removed:
                    print(f"  Lost {consequence.get('quantity', 1)}x {target_name} from inventory.")
                else:
                    print(f"  No {target_name} found to lose.")
            else:
                self._remove_random_inventory_item()
        elif consequence_type == "hp_loss" and hasattr(self.character, "hp"):
            amount = int(value or 0)
            self.character.hp = max(0, self.character.hp - amount)
            print(f"  Lost {amount} HP. Current HP: {self.character.hp}")

    def _handle_shop_item_theft(self):
        shop = getattr(self.game_manager, "shop", None) if self.game_manager else None
        if shop and getattr(shop, "inventory", None):
            stolen_item = random.choice(shop.inventory)
            shop.inventory.remove(stolen_item)
            print(
                f"  A thief makes off with {stolen_item.name} from your shop inventory!"
            )
        else:
            print("  The thief finds nothing of value to steal from your shop.")

    def _remove_random_inventory_item(self):
        if not hasattr(self.character, "inventory") or not self.character.inventory:
            print("  Nothing in your personal inventory to lose.")
            return

        lost_item = random.choice(self.character.inventory)
        if hasattr(self.character, "remove_specific_item_from_inventory"):
            self.character.remove_specific_item_from_inventory(lost_item)
        else:
            self.character.inventory.remove(lost_item)
        print(f"  Lost {lost_item.name} from your personal inventory.")


# --- Skill Check Event Definitions ---

event_goblin_scout = Event(
    name="Goblin Scout",
    description="You spot a goblin sneaking around outside your shop, clearly casing the place.",
    options=[
        SkillCheckOption(
            prompt="Keep an eye on the goblin's movements",
            skill="Perception",
            base_dc=13,
            dc_scaling=0.7,
            success={
                "message": "You track the goblin until it realizes it's being watched and flees, dropping a crude trinket in its panic.",
                "effects": {
                    "character_xp_gain": 35,
                    "gold_change": 8,
                    "item_rewards": [
                        {
                            "name": "Goblin Trinket",
                            "description": "A crude charm carved from bone.",
                            "base_value": 5,
                            "item_type": "trinket",
                            "quality": "Common",
                        }
                    ],
                },
            },
            failure={
                "message": "The goblin slips from sight and later a shelf looks lighter than before.",
                "effects": {
                    "character_xp_loss": 10,
                    "consequence": {
                        "type": "steal_shop_item",
                        "message": "Something goes missing from the storefront!",
                    },
                },
            },
        ),
        SkillCheckOption(
            prompt="Set a snare where the goblin keeps circling",
            skill="Survival",
            base_dc=15,
            dc_scaling=0.8,
            item_advantage={
                "item_name": "Sturdy Branch",
                "description": "A sturdy branch can brace the snare, reducing the difficulty.",
                "dc_modifier": -2,
            },
            success={
                "message": "Your trap snaps shut, scaring the goblin into dropping a bundle before it bolts.",
                "effects": {
                    "character_xp_gain": 45,
                    "item_rewards": [
                        {
                            "name": "Snare Components",
                            "description": "Useful bits salvaged from the goblin's pack.",
                            "base_value": 12,
                            "item_type": "component",
                            "quality": "Common",
                        }
                    ],
                },
            },
            failure={
                "message": "The goblin notices the trap and springs it harmlessly, scampering off with a mocking cackle.",
                "effects": {
                    "character_xp_loss": 10,
                    "consequence": {
                        "type": "lose_inventory_item",
                        "message": "In the commotion something small disappears from your pack.",
                    },
                },
            },
        ),
        SkillCheckOption(
            prompt="Shadow the goblin to learn where it reports",
            skill="Stealth",
            base_dc=16,
            dc_scaling=1.0,
            success={
                "message": "You follow unseen and catch the scout off guard, recovering a pouch of pilfered goods.",
                "effects": {
                    "character_xp_gain": 55,
                    "gold_change": 12,
                    "item_rewards": [
                        {
                            "name": "Goblin Satchel",
                            "description": "Stuffed with assorted curiosities and scrap coin.",
                            "base_value": 14,
                            "item_type": "container",
                            "quality": "Common",
                        }
                    ],
                },
            },
            failure={
                "message": "You lose sight of the scout and it circles back, prying open a window while you're away.",
                "effects": {
                    "character_xp_loss": 15,
                    "consequence": {
                        "type": "steal_shop_item",
                        "message": "The goblin nicks something valuable from the shop!",
                    },
                },
            },
        ),
    ],
    min_level=1,
    max_level=3,
    weight=3,
)

event_stalled_caravan = Event(
    name="Stalled Caravan",
    description="A small merchant caravan has a wagon stuck in the muddy road outside town.",
    options=[
        SkillCheckOption(
            prompt="Put your shoulder into freeing the wagon",
            skill="Athletics",
            base_dc=14,
            dc_scaling=0.6,
            success={
                "message": "With a hearty shove you help rock the wagon free. The merchants tip you for the effort.",
                "effects": {
                    "character_xp_gain": 30,
                    "gold_change": 10,
                    "item_rewards": [
                        {
                            "name": "Merchant's IOU",
                            "description": "A promise of a future discount at the caravan's stall.",
                            "base_value": 8,
                            "item_type": "document",
                            "quality": "Common",
                        }
                    ],
                },
            },
            failure={
                "message": "The wagon barely budges and you pull a muscle in the attempt.",
                "effects": {
                    "character_xp_loss": 10,
                    "consequence": {
                        "type": "hp_loss",
                        "value": 3,
                        "message": "Strained muscles leave you aching.",
                    },
                },
            },
        ),
        SkillCheckOption(
            prompt="Rally bystanders to help",
            skill="Persuasion",
            base_dc=13,
            dc_scaling=0.5,
            item_advantage={
                "item_name": "Traveler's Bread",
                "prompt": "Offer Traveler's Bread to win everyone over? (y/n): ",
                "auto_success": True,
                "consumes_item": True,
                "success_override": {
                    "message": "Your generosity wins the crowd. The wagon is freed in moments and the merchants insist you take a care package.",
                    "effects": {
                        "character_xp_gain": 45,
                        "gold_change": 12,
                        "item_rewards": [
                            {
                                "name": "Caravan Care Package",
                                "description": "Packed snacks and a note of gratitude.",
                                "base_value": 15,
                                "item_type": "supply",
                                "quality": "Common",
                            }
                        ],
                    },
                },
            },
            success={
                "message": "Your rousing words motivate the bystanders to lend a hand.",
                "effects": {
                    "character_xp_gain": 35,
                    "gold_change": 8,
                },
            },
            failure={
                "message": "The crowd remains apathetic and the merchants trudge on without your aid.",
                "effects": {
                    "character_xp_loss": 10,
                },
            },
        ),
        SkillCheckOption(
            prompt="Improvise a small enchantment to lighten the load",
            skill="Arcana",
            base_dc=16,
            dc_scaling=0.8,
            success={
                "message": "A shimmer of magic makes the wagon nearly weightless for a moment, drawing amazed applause.",
                "effects": {
                    "character_xp_gain": 50,
                    "item_rewards": [
                        {
                            "name": "Enchanted Axle Diagram",
                            "description": "Notes on reinforcing wagon wheels the arcane way.",
                            "base_value": 18,
                            "item_type": "schematic",
                            "quality": "Uncommon",
                        }
                    ],
                },
            },
            failure={
                "message": "Your magic sputters, and the merchants eye you suspiciously.",
                "effects": {
                    "character_xp_loss": 15,
                    "consequence": {
                        "type": "lose_gold",
                        "value": 5,
                        "message": "You reimburse them for wasted time.",
                    },
                },
            },
        ),
    ],
    min_level=1,
    max_level=4,
    weight=2,
)

event_wandering_spirit = Event(
    name="Wandering Spirit",
    description="A restless spirit drifts through your doorway, wailing softly for closure.",
    options=[
        SkillCheckOption(
            prompt="Offer prayers to guide the spirit onward",
            skill="Religion",
            base_dc=15,
            dc_scaling=0.9,
            success={
                "message": "Sacred words soothe the spirit, which leaves behind a fragrant wisp as thanks.",
                "effects": {
                    "character_xp_gain": 60,
                    "gold_change": 15,
                    "item_rewards": [
                        {
                            "name": "Blessed Incense",
                            "description": "Lingering essence from a grateful spirit.",
                            "base_value": 20,
                            "item_type": "ritual",
                            "quality": "Uncommon",
                        }
                    ],
                },
            },
            failure={
                "message": "The spirit recoils, lashing out before vanishing into the night.",
                "effects": {
                    "character_xp_loss": 15,
                    "consequence": {
                        "type": "hp_loss",
                        "value": 5,
                        "message": "The chill of the grave saps your vitality.",
                    },
                },
            },
        ),
        SkillCheckOption(
            prompt="Perform an uplifting song to calm it",
            skill="Performance",
            base_dc=16,
            dc_scaling=1.0,
            success={
                "message": "Your melody steadies the spirit, which harmonizes before fading and leaving behind resonant chimes.",
                "effects": {
                    "character_xp_gain": 55,
                    "item_rewards": [
                        {
                            "name": "Silver Chimes",
                            "description": "They ring faintly when restless souls approach.",
                            "base_value": 22,
                            "item_type": "trinket",
                            "quality": "Uncommon",
                        }
                    ],
                },
            },
            failure={
                "message": "Your notes falter and the spirit's wails unsettle customers nearby.",
                "effects": {
                    "character_xp_loss": 15,
                    "consequence": {
                        "type": "lose_inventory_item",
                        "message": "In the commotion something tumbles from a shelf and shatters.",
                    },
                },
            },
        ),
        SkillCheckOption(
            prompt="Discern what unfinished business binds it",
            skill="Insight",
            base_dc=14,
            dc_scaling=0.8,
            success={
                "message": "You identify the source of its sorrow and provide the words it needed to hear.",
                "effects": {
                    "character_xp_gain": 45,
                    "gold_change": 10,
                },
            },
            failure={
                "message": "You misinterpret the spirit's gestures, prolonging its torment.",
                "effects": {
                    "character_xp_loss": 10,
                },
            },
        ),
    ],
    min_level=2,
    max_level=5,
    weight=2,
)

event_runaway_cart = Event(
    name="Runaway Cart",
    description="A delivery cart breaks loose on the hill above your shop, barreling toward the market.",
    options=[
        SkillCheckOption(
            prompt="Leap aboard and wrestle the reins",
            skill="Acrobatics",
            base_dc=14,
            dc_scaling=0.7,
            success={
                "message": "You land on the cart and bring it to a dramatic stop, saving the market stalls below.",
                "effects": {
                    "character_xp_gain": 40,
                    "gold_change": 10,
                },
            },
            failure={
                "message": "You miss your footing and the cart clips your shoulder as it rumbles by.",
                "effects": {
                    "character_xp_loss": 10,
                    "consequence": {
                        "type": "hp_loss",
                        "value": 4,
                    },
                },
            },
        ),
        SkillCheckOption(
            prompt="Calm the panicked beast pulling the cart",
            skill="Animal Handling",
            base_dc=13,
            dc_scaling=0.6,
            item_advantage={
                "item_name": "Clean Water",
                "prompt": "Splash Clean Water to cool the beast? (y/n): ",
                "auto_success": True,
                "consumes_item": True,
                "success_override": {
                    "message": "The water steadies the animal immediately. The grateful owner rewards you with supplies.",
                    "effects": {
                        "character_xp_gain": 40,
                        "item_rewards": [
                            {
                                "name": "Reinforced Harness",
                                "description": "Straps upgraded with comforting padding.",
                                "base_value": 16,
                                "item_type": "tool",
                                "quality": "Common",
                            }
                        ],
                    },
                },
            },
            success={
                "message": "A steady voice and firm hand bring the beast back under control.",
                "effects": {
                    "character_xp_gain": 35,
                },
            },
            failure={
                "message": "The beast bucks harder and the cart slams into a fence.",
                "effects": {
                    "character_xp_loss": 10,
                    "consequence": {
                        "type": "steal_shop_item",
                        "message": "During the chaos, someone pilfers from your unattended storefront.",
                    },
                },
            },
        ),
        SkillCheckOption(
            prompt="Brace the road with barrels and crates",
            skill="Athletics",
            base_dc=15,
            dc_scaling=0.7,
            success={
                "message": "You skid heavy crates into place, slowing the cart enough for others to stop it.",
                "effects": {
                    "character_xp_gain": 45,
                    "item_rewards": [
                        {
                            "name": "Market Voucher",
                            "description": "Redeemable for a discount with grateful vendors.",
                            "base_value": 10,
                            "item_type": "document",
                            "quality": "Common",
                        }
                    ],
                },
            },
            failure={
                "message": "You can't get the barricade in place in time and the cart crashes through.",
                "effects": {
                    "character_xp_loss": 12,
                },
            },
        ),
    ],
    min_level=1,
    max_level=3,
    weight=3,
)

event_midnight_burglary = Event(
    name="Midnight Burglary",
    description="After closing, you notice signs that someone is trying to force the back door of your shop.",
    options=[
        SkillCheckOption(
            prompt="Stalk the intruder and catch them red-handed",
            skill="Stealth",
            base_dc=15,
            dc_scaling=0.9,
            success={
                "message": "You melt into the shadows, surprising the would-be thief and sending them running empty-handed.",
                "effects": {
                    "character_xp_gain": 55,
                    "gold_change": 15,
                },
            },
            failure={
                "message": "A loose board creaks and the burglar bolts with whatever they already pocketed.",
                "effects": {
                    "character_xp_loss": 15,
                    "consequence": {
                        "type": "steal_shop_item",
                        "message": "The thief escapes with stolen stock!",
                    },
                },
            },
        ),
        SkillCheckOption(
            prompt="Inspect the door for clues to their identity",
            skill="Investigation",
            base_dc=14,
            dc_scaling=0.8,
            item_advantage={
                "item_name": "Crude Lockpick",
                "description": "Using your own lockpicks lets you study the tampered tumblers more precisely.",
                "dc_modifier": -3,
            },
            success={
                "message": "You find a distinctive tool mark that leads to a bounty poster in town.",
                "effects": {
                    "character_xp_gain": 45,
                    "item_rewards": [
                        {
                            "name": "Bounty Hunter's Notice",
                            "description": "Evidence linking the burglar to a known thief.",
                            "base_value": 18,
                            "item_type": "document",
                            "quality": "Common",
                        }
                    ],
                },
            },
            failure={
                "message": "The trail goes cold and the door suffers more damage from your probing.",
                "effects": {
                    "character_xp_loss": 12,
                    "consequence": {
                        "type": "lose_gold",
                        "value": 6,
                        "message": "Repairs cost a handful of coins.",
                    },
                },
            },
        ),
        SkillCheckOption(
            prompt="Bellow a warning to send the culprit fleeing",
            skill="Intimidation",
            base_dc=15,
            dc_scaling=0.9,
            success={
                "message": "Your thunderous shout rattles the alley. The intruder drops a satchel while scrambling away.",
                "effects": {
                    "character_xp_gain": 50,
                    "item_rewards": [
                        {
                            "name": "Shadowed Satchel",
                            "description": "Contains a few stolen odds and ends.",
                            "base_value": 20,
                            "item_type": "container",
                            "quality": "Common",
                        }
                    ],
                },
            },
            failure={
                "message": "Your voice cracks and the burglar laughs while slipping away.",
                "effects": {
                    "character_xp_loss": 12,
                },
            },
        ),
    ],
    min_level=2,
    max_level=5,
    weight=2,
)

event_arcane_backlash = Event(
    name="Arcane Backlash",
    description="A miscast spell from a nearby apprentice sends wild magic flaring toward your storefront.",
    options=[
        SkillCheckOption(
            prompt="Counter the surge with practiced gestures",
            skill="Arcana",
            base_dc=17,
            dc_scaling=1.0,
            success={
                "message": "You weave a counterspell that diffuses the backlash into harmless sparks.",
                "effects": {
                    "character_xp_gain": 65,
                    "item_rewards": [
                        {
                            "name": "Arcane Residue",
                            "description": "Crystallized motes of spell energy.",
                            "base_value": 25,
                            "item_type": "component",
                            "quality": "Uncommon",
                        }
                    ],
                },
            },
            failure={
                "message": "The surge overloads your senses and scorches a display stand.",
                "effects": {
                    "character_xp_loss": 20,
                    "consequence": {
                        "type": "lose_inventory_item",
                        "message": "An item crackles with unstable energy and is ruined.",
                    },
                },
            },
        ),
        SkillCheckOption(
            prompt="Recall a historical ward to redirect the energy",
            skill="History",
            base_dc=16,
            dc_scaling=0.9,
            success={
                "message": "You sketch an ancient rune that guides the energy into a safe spiral.",
                "effects": {
                    "character_xp_gain": 60,
                    "gold_change": 18,
                },
            },
            failure={
                "message": "Your memory falters and the rune fizzles uselessly.",
                "effects": {
                    "character_xp_loss": 18,
                },
            },
        ),
        SkillCheckOption(
            prompt="Manipulate the wild magic with nimble fingers",
            skill="Sleight of Hand",
            base_dc=18,
            dc_scaling=1.1,
            item_advantage={
                "item_name": "Lucky Charm",
                "description": "Your Lucky Charm hums with resonance, easing the chaotic flow.",
                "dc_modifier": -4,
            },
            success={
                "message": "You twist the arcane threads into a shimmering lattice and siphon off the excess power.",
                "effects": {
                    "character_xp_gain": 70,
                    "item_rewards": [
                        {
                            "name": "Wildspark Filament",
                            "description": "A strand of condensed magic.",
                            "base_value": 28,
                            "item_type": "component",
                            "quality": "Rare",
                        }
                    ],
                },
            },
            failure={
                "message": "The magic lashes back and singes your sleeves.",
                "effects": {
                    "character_xp_loss": 20,
                    "consequence": {
                        "type": "hp_loss",
                        "value": 6,
                    },
                },
            },
        ),
    ],
    min_level=3,
    max_level=5,
    weight=1,
)

event_noble_inspection = Event(
    name="Noble Inspection",
    description="A local noble announces an impromptu inspection of your wares and business practices.",
    options=[
        SkillCheckOption(
            prompt="Charm the noble with refined manners",
            skill="Persuasion",
            base_dc=15,
            dc_scaling=0.8,
            item_advantage={
                "item_name": "Simple Bandages",
                "description": "Presenting immaculate bandages showcases your preparedness, easing the scrutiny.",
                "dc_modifier": -2,
            },
            success={
                "message": "Your poise impresses the noble, who leaves a favorable remark in the town ledger.",
                "effects": {
                    "character_xp_gain": 45,
                    "gold_change": 14,
                },
            },
            failure={
                "message": "Your greeting falls flat and the noble remains unimpressed.",
                "effects": {
                    "character_xp_loss": 12,
                },
            },
        ),
        SkillCheckOption(
            prompt="Quote trade precedents to justify your pricing",
            skill="History",
            base_dc=16,
            dc_scaling=0.9,
            success={
                "message": "You cite relevant decrees flawlessly, and the noble nods appreciatively.",
                "effects": {
                    "character_xp_gain": 55,
                    "item_rewards": [
                        {
                            "name": "Noble Seal of Approval",
                            "description": "Proof that your shop passed an official inspection.",
                            "base_value": 24,
                            "item_type": "document",
                            "quality": "Uncommon",
                        }
                    ],
                },
            },
            failure={
                "message": "You mix up dates and the noble's steward gently corrects you in front of patrons.",
                "effects": {
                    "character_xp_loss": 15,
                },
            },
        ),
        SkillCheckOption(
            prompt="Distract from shortcomings with a flashy demonstration",
            skill="Deception",
            base_dc=17,
            dc_scaling=1.0,
            success={
                "message": "The noble applauds your showmanship and overlooks the dust on the shelves.",
                "effects": {
                    "character_xp_gain": 60,
                    "gold_change": 18,
                },
            },
            failure={
                "message": "The ruse fails and the noble scribbles a stern note.",
                "effects": {
                    "character_xp_loss": 18,
                    "consequence": {
                        "type": "lose_gold",
                        "value": 10,
                        "message": "A fine is levied for minor violations.",
                    },
                },
            },
        ),
    ],
    min_level=2,
    max_level=5,
    weight=2,
)

event_smothered_ember = Event(
    name="Smoldering Ember",
    description="A stray ember from a forest fire lands near your shop, threatening to ignite nearby crates.",
    options=[
        SkillCheckOption(
            prompt="Identify the safest way to contain the ember",
            skill="Nature",
            base_dc=13,
            dc_scaling=0.6,
            success={
                "message": "You recognize the ember's behavior and smother it before it spreads.",
                "effects": {
                    "character_xp_gain": 35,
                },
            },
            failure={
                "message": "The ember flares when you prod it incorrectly.",
                "effects": {
                    "character_xp_loss": 10,
                    "consequence": {
                        "type": "lose_inventory_item",
                        "message": "A crate of goods catches fire and is ruined.",
                    },
                },
            },
        ),
        SkillCheckOption(
            prompt="Stamp it out methodically",
            skill="Survival",
            base_dc=14,
            dc_scaling=0.7,
            success={
                "message": "With practiced motions you smother the ember and salvage usable charcoal.",
                "effects": {
                    "character_xp_gain": 40,
                    "item_rewards": [
                        {
                            "name": "Charred Sapling",
                            "description": "A piece of wood infused with lingering heat.",
                            "base_value": 12,
                            "item_type": "component",
                            "quality": "Common",
                        }
                    ],
                },
            },
            failure={
                "message": "The ember scorches your boots before you can fully extinguish it.",
                "effects": {
                    "character_xp_loss": 12,
                    "consequence": {
                        "type": "hp_loss",
                        "value": 3,
                    },
                },
            },
        ),
        SkillCheckOption(
            prompt="Treat nearby materials to keep them from igniting",
            skill="Medicine",
            base_dc=12,
            dc_scaling=0.5,
            item_advantage={
                "item_name": "Clean Water",
                "description": "Dousing the area first makes the task trivial.",
                "auto_success": True,
                "consumes_item": True,
                "success_override": {
                    "message": "A quick splash of water renders the ember harmless, and you gather usable soot.",
                    "effects": {
                        "character_xp_gain": 38,
                        "item_rewards": [
                            {
                                "name": "Cooling Salve",
                                "description": "A simple mixture created from the collected soot.",
                                "base_value": 14,
                                "item_type": "potion",
                                "quality": "Common",
                                "is_consumable": True,
                            }
                        ],
                    },
                },
            },
            success={
                "message": "Careful application of wet cloths keeps the ember from spreading.",
                "effects": {
                    "character_xp_gain": 30,
                },
            },
            failure={
                "message": "Your efforts smear ash everywhere, creating extra cleanup.",
                "effects": {
                    "character_xp_loss": 8,
                },
            },
        ),
    ],
    min_level=1,
    max_level=4,
    weight=2,
)

SAMPLE_EVENTS = [
    event_goblin_scout,
    event_stalled_caravan,
    event_wandering_spirit,
    event_runaway_cart,
    event_midnight_burglary,
    event_arcane_backlash,
    event_noble_inspection,
    event_smothered_ember,
]

if __name__ == "__main__":
    print("--- Event System Test ---")
    try:
        from .character import Character
        from .item import Item
        print("Successfully imported .character and .item for testing.")
    except ImportError as e:
        print(f"Could not import .character or .item for full test using relative import: {e}")
        try:
            from character import Character
            from item import Item
            print("Successfully imported character and item using direct import.")
        except ImportError as e2:
            print(f"Could not import Character/Item using direct import either: {e2}")
            print("Using placeholder Character/Item classes. Some event effects might not fully apply.")
            if 'Character' not in globals():
                class Character: # type: ignore
                    def __init__(self, name="Test Player"):
                        self.name = name; self.stats = {"STR":10,"DEX":10,"CON":10,"INT":10,"WIS":10,"CHA":10}; self.stat_bonuses = {}
                        self.xp = 0; self.pending_xp = 0; self.gold = 100; self.inventory = []
                    def get_effective_stat(self,stat_name): return self.stats.get(stat_name,0)+self.stat_bonuses.get(stat_name,0)
                    def _calculate_modifier(self,stat_score,is_base_stat_score=False,stat_name_for_effective="CON"): return (self.get_effective_stat(stat_name_for_effective)-10)//2 if not is_base_stat_score else (stat_score-10)//2
                    def perform_skill_check(self,skill_name,dc,can_use_reroll_item=True): print(f"P-SKILL: {skill_name} DC{dc}"); return random.choice([True,False])
                    def award_xp(self,amount): self.pending_xp +=amount; print(f"P-AWARD_XP: {amount} Pending: {self.pending_xp}"); return amount
                    def commit_pending_xp(self): actual=self.pending_xp; self.xp+=actual; self.pending_xp=0; print(f"P-COMMIT_XP: {actual} Total: {self.xp}"); return actual
                    def add_item_to_inventory(self,item): self.inventory.append(item); print(f"P-ADD_ITEM: {item.name}")
                    def display_character_info(self): print(f"P-INFO: {self.name}, XP:{self.xp}, PendingXP:{self.pending_xp}, Gold:{self.gold}, Inv:{[i.name for i in self.inventory[:2]]}")
                    def roll_stats(self): print("P-ROLL_STATS")
            if 'Item' not in globals(): # type: ignore
                class Item: # type: ignore
                    def __init__(self,name,description,base_value,item_type,quality,effects=None,is_consumable=False,is_magical=False,is_attunement=False):
                        self.name=name;self.description=description;self.effects=effects or {};self.is_consumable=is_consumable;self.base_value=base_value;self.item_type=item_type;self.quality=quality
                    def __repr__(self): return f"Item({self.name})"

    test_char = Character(name="Test Event Player") # type: ignore
    test_char.stats = {"STR": 12, "DEX": 10, "CON": 14, "INT": 10, "WIS": 16, "CHA": 8}
    if hasattr(test_char, 'roll_stats'): test_char.roll_stats()

    try:
        lucky_charm = Item(name="Lucky Charm",description="Reroll",base_value=0,item_type="trinket",quality="Rare",effects={"allow_reroll":True},is_consumable=True)
        if hasattr(test_char, 'add_item_to_inventory'): test_char.add_item_to_inventory(lucky_charm)
    except Exception as e: print(f"Could not create/add Lucky Charm: {e}")

    if hasattr(test_char, 'display_character_info'): test_char.display_character_info()

    # Mock GameManager for EventManager testing if actual GameManager is not available/suitable for unit test
    class MockGameManager:
        def __init__(self):
            self.time = lambda: None # Mock time object
            setattr(self.time, 'get_current_datetime', lambda: datetime.datetime.now()) # Mock time method
            self.character = test_char # EventManager needs character via game_manager or direct
            self.journal = []
        def add_journal_entry(self, action_type, summary, details=None, outcome=None, timestamp=None):
            print(f"MOCK_GM_JOURNAL: Type='{action_type}', Summary='{summary}', Outcome='{outcome}'")
            # Basic journal add for testing if needed
            entry_ts = timestamp if timestamp else (self.time.get_current_datetime() if hasattr(self.time, 'get_current_datetime') else datetime.datetime.now())
            if isinstance(entry_ts, str) : entry_ts = datetime.datetime.fromisoformat(entry_ts) # Basic parsing if string

            self.journal.append({"ts":entry_ts, "type":action_type, "summary":summary, "details":details, "outcome":outcome})


    # Use mock_gm if full GameManager isn't desired for this test scope
    mock_gm = MockGameManager()
    # event_manager = EventManager(character=test_char) # Old init
    event_manager = EventManager(character=test_char, game_manager=mock_gm)


    print("\n--- Resolving Specific Event: Lucky Find ---")
    event_manager.resolve_event(event_lucky_find)
    if hasattr(test_char, 'display_character_info'): test_char.display_character_info()

    print("\n--- Resolving Specific Event: Shady Customer (WIS DC 14) ---")
    event_manager.resolve_event(event_shady_customer)
    if hasattr(test_char, 'display_character_info'): test_char.display_character_info()

    print("\n--- Resolving Specific Event: Persuade Guard (CHA DC 15) ---")
    event_manager.resolve_event(event_persuade_guard)
    if hasattr(test_char, 'display_character_info'): test_char.display_character_info()

    has_charm = False
    if hasattr(test_char, 'inventory') and isinstance(test_char.inventory, list):
        has_charm = any(getattr(item, 'name', None) == "Lucky Charm" for item in test_char.inventory)
    print(f"Player still has Lucky Charm: {has_charm}")

    print("\n--- Triggering Random Events ---")
    for i in range(3):
        print(f"Random Event {i+1}:")
        event_name = event_manager.trigger_random_event(SAMPLE_EVENTS)
        print(f"Triggered event: {event_name}")
        if hasattr(test_char, 'display_character_info'): test_char.display_character_info()

    if hasattr(test_char, 'commit_pending_xp'):
        print("\n--- Committing XP at end of test ---")
        test_char.commit_pending_xp()
        if hasattr(test_char, 'display_character_info'): test_char.display_character_info()

    print("\n--- Event System Test Complete ---")
