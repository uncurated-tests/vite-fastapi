from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Dict, List, Optional, TypedDict
import random
import time
import uuid


app = FastAPI(title="Starline Salvage")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

MAP_SIZE = 5
GOAL_CREDITS = 120
MAX_FUEL = 12
MAX_HULL = 10


class ActionRequest(BaseModel):
    game_id: str
    action: str
    direction: Optional[str] = None
    target_id: Optional[str] = None
    item: Optional[str] = None


class Anomaly(TypedDict):
    id: str
    name: str
    x: int
    y: int
    value: int
    risk: int
    collected: bool


class Station(TypedDict):
    id: str
    name: str
    x: int
    y: int


class PendingEventDetail(TypedDict, total=False):
    type: str
    threat: int
    reward: int
    description: str


class CargoItem(TypedDict):
    id: str
    name: str
    value: int
    quality: str


class Hazard(TypedDict):
    type: str
    x: int
    y: int


class Reputation(TypedDict):
    trader: int
    pirate: int
    security: int


class Upgrades(TypedDict):
    engine: int
    shield: int
    scanner: int
    cargo: int


class GameState(BaseModel):
    id: str
    seed: int
    turn: int
    x: int
    y: int
    fuel: int
    hull: int
    credits: int
    status: str
    log: List[str]
    anomalies: List[Anomaly]
    stations: List[Station]
    hazards: List[Hazard]
    cargo: List[CargoItem]
    upgrades: Upgrades
    reputation: Reputation
    pending_event: Optional[PendingEventDetail]


games: Dict[str, GameState] = {}


def generate_anomalies(seed: int) -> List[Anomaly]:
    rng = random.Random(seed)
    anomalies = []
    names = [
        "Derelict Skiff",
        "Glitter Cache",
        "Drift Beacon",
        "Ice Vault",
        "Hollow Freighter",
        "Cracked Probe",
        "Solar Wreck",
        "Echo Relay",
        "Quiet Tomb",
        "Shard Garden",
    ]
    for _ in range(10):
        name = rng.choice(names)
        x = rng.randrange(MAP_SIZE)
        y = rng.randrange(MAP_SIZE)
        value = rng.randint(10, 40)
        risk = rng.randint(1, 4)
        anomaly_id = uuid.uuid4().hex
        anomalies.append(
            {
                "id": anomaly_id,
                "name": name,
                "x": x,
                "y": y,
                "value": value,
                "risk": risk,
                "collected": False,
            }
        )
    return anomalies


def generate_stations(seed: int) -> List[Station]:
    rng = random.Random(seed + 4242)
    names = [
        "Cinder Tradepost",
        "Nova Exchange",
        "Kepler Bazaar",
        "Drydock 19",
        "Marrow Port",
    ]
    stations: List[Station] = []
    while len(stations) < 3:
        x = rng.randrange(MAP_SIZE)
        y = rng.randrange(MAP_SIZE)
        if x == 0 and y == 0:
            continue
        if any(s["x"] == x and s["y"] == y for s in stations):
            continue
        stations.append(
            {
                "id": uuid.uuid4().hex,
                "name": rng.choice(names),
                "x": x,
                "y": y,
            }
        )
    return stations


def generate_hazards(seed: int) -> List[Hazard]:
    rng = random.Random(seed + 2024)
    hazard_types = ["nebula", "storm", "asteroid"]
    hazards: List[Hazard] = []
    while len(hazards) < 6:
        x = rng.randrange(MAP_SIZE)
        y = rng.randrange(MAP_SIZE)
        if x == 0 and y == 0:
            continue
        if any(h["x"] == x and h["y"] == y for h in hazards):
            continue
        hazards.append({"type": rng.choice(hazard_types), "x": x, "y": y})
    return hazards


def clamp(value: int, minimum: int, maximum: int) -> int:
    return max(minimum, min(maximum, value))


def adjust_reputation(state: GameState, faction: str, delta: int) -> None:
    current = state.reputation.get(faction, 0)
    state.reputation[faction] = clamp(current + delta, -3, 3)


def current_hazard(state: GameState) -> Optional[Hazard]:
    return next(
        (h for h in state.hazards if h["x"] == state.x and h["y"] == state.y),
        None,
    )


def cargo_capacity(state: GameState) -> int:
    return 3 + state.upgrades["cargo"] * 2


def create_cargo_item(name: str, value: int) -> CargoItem:
    if value <= 18:
        quality = "common"
    elif value <= 30:
        quality = "rare"
    else:
        quality = "legendary"
    return {
        "id": uuid.uuid4().hex,
        "name": name,
        "value": value,
        "quality": quality,
    }


def market_multiplier(state: GameState) -> float:
    station = current_station(state)
    if not station:
        return 1.0
    seed = f"{state.seed}-{station['id']}-{state.turn // 3}"
    rng = random.Random(seed)
    return 0.85 + rng.random() * 0.5


def trade_discount(state: GameState) -> float:
    return max(0.8, 1.0 - 0.05 * state.reputation["trader"])


def station_offers(state: GameState) -> List[Dict[str, object]]:
    discount = trade_discount(state)
    offers = [
        {
            "id": "fuel_cell",
            "label": "Fuel Cells (+2 fuel)",
            "price": 4,
        },
        {
            "id": "hull_patch",
            "label": "Hull Patch (+1 hull)",
            "price": 6,
        },
        {
            "id": "upgrade_engine",
            "label": "Engine Upgrade (+efficiency)",
            "price": 14,
        },
        {
            "id": "upgrade_shield",
            "label": "Shield Upgrade (+protection)",
            "price": 12,
        },
        {
            "id": "upgrade_scanner",
            "label": "Scanner Upgrade (+value)",
            "price": 10,
        },
        {
            "id": "upgrade_cargo",
            "label": "Cargo Upgrade (+2 cap)",
            "price": 12,
        },
    ]
    for offer in offers:
        offer["price"] = max(1, int(round(offer["price"] * discount)))
    return offers


def offer_by_id(state: GameState, item_id: str) -> Optional[Dict[str, object]]:
    return next(
        (offer for offer in station_offers(state) if offer["id"] == item_id), None
    )


def current_station(state: GameState) -> Optional[Station]:
    return next(
        (s for s in state.stations if s["x"] == state.x and s["y"] == state.y),
        None,
    )


def public_state(
    state: GameState, nearby: Optional[List[Dict[str, object]]] = None
) -> Dict[str, object]:
    station = current_station(state)
    hazard = current_hazard(state)
    return {
        "id": state.id,
        "turn": state.turn,
        "x": state.x,
        "y": state.y,
        "fuel": state.fuel,
        "hull": state.hull,
        "credits": state.credits,
        "status": state.status,
        "log": state.log[-8:],
        "mapSize": MAP_SIZE,
        "goalCredits": GOAL_CREDITS,
        "nearby": nearby or [],
        "station": {
            "id": station["id"],
            "name": station["name"],
            "offers": station_offers(state),
            "marketMultiplier": round(market_multiplier(state), 2),
        }
        if station
        else None,
        "stations": [
            {"x": s["x"], "y": s["y"], "name": s["name"]} for s in state.stations
        ],
        "hazards": state.hazards,
        "hazard": hazard,
        "cargo": state.cargo,
        "cargoCapacity": cargo_capacity(state),
        "upgrades": state.upgrades,
        "reputation": state.reputation,
        "pendingEvent": state.pending_event,
    }


def update_status(state: GameState) -> None:
    if state.hull <= 0:
        state.status = "lost"
    elif state.credits >= GOAL_CREDITS and state.x == 0 and state.y == 0:
        state.status = "won"
    else:
        state.status = "active"


@app.get("/api/health")
def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.post("/api/new-game")
def new_game() -> Dict[str, object]:
    rng = random.Random(time.time())
    seed = rng.randint(1, 999999)
    game_id = uuid.uuid4().hex
    state = GameState(
        id=game_id,
        seed=seed,
        turn=1,
        x=0,
        y=0,
        fuel=MAX_FUEL,
        hull=MAX_HULL,
        credits=20,
        status="active",
        log=["Docked at Base. Systems green."],
        anomalies=generate_anomalies(seed),
        stations=generate_stations(seed),
        hazards=generate_hazards(seed),
        cargo=[],
        upgrades={"engine": 0, "shield": 0, "scanner": 0, "cargo": 0},
        reputation={"trader": 0, "pirate": 0, "security": 0},
        pending_event=None,
    )
    games[game_id] = state
    return public_state(state)


@app.post("/api/act")
def act(request: ActionRequest) -> Dict[str, object]:
    state = games.get(request.game_id)
    if not state:
        raise HTTPException(status_code=404, detail="Game not found")

    if state.status != "active":
        return public_state(state)

    action = request.action.lower()
    rng = random.Random(state.seed + state.turn * 31 + state.x * 13 + state.y * 7)
    nearby: Optional[List[Dict[str, object]]] = None

    event_actions = {"fight", "bribe", "evade", "assist", "ignore", "board"}
    if state.pending_event and action not in event_actions:
        raise HTTPException(status_code=400, detail="Resolve the encounter first")

    if action == "scan":
        nearby = [
            {"id": a["id"], "name": a["name"], "value": a["value"], "risk": a["risk"]}
            for a in state.anomalies
            if (not a["collected"] and a["x"] == state.x and a["y"] == state.y)
        ]
        hazard = current_hazard(state)
        if hazard and hazard["type"] == "nebula" and state.upgrades["scanner"] == 0:
            nearby = [entry for entry in nearby if rng.random() < 0.5]
            state.log.append("Nebula interference cut scan clarity.")
        if nearby:
            state.log.append(f"Scan pinged {len(nearby)} salvage signatures.")
        else:
            state.log.append("Scan found nothing but cold dust.")
    elif action == "travel":
        if state.fuel <= 0:
            raise HTTPException(status_code=400, detail="Out of fuel")
        direction = (request.direction or "").lower()
        dx, dy = 0, 0
        if direction == "n":
            dy = -1
        elif direction == "s":
            dy = 1
        elif direction == "w":
            dx = -1
        elif direction == "e":
            dx = 1
        else:
            raise HTTPException(status_code=400, detail="Invalid direction")

        new_x = state.x + dx
        new_y = state.y + dy
        if new_x < 0 or new_x >= MAP_SIZE or new_y < 0 or new_y >= MAP_SIZE:
            raise HTTPException(status_code=400, detail="Out of bounds")

        state.x = new_x
        state.y = new_y
        fuel_cost = 1
        if (
            state.upgrades["engine"] > 0
            and rng.random() < 0.2 * state.upgrades["engine"]
        ):
            fuel_cost = 0
            state.log.append("Engine upgrade saved fuel on the burn.")
        state.fuel = max(0, state.fuel - fuel_cost)

        hazard = current_hazard(state)
        if hazard and hazard["type"] == "asteroid" and state.upgrades["engine"] == 0:
            if state.fuel > 0:
                state.fuel -= 1
                state.log.append("Asteroid belt forced extra fuel burn.")
            else:
                state.hull -= 1
                state.log.append("Asteroids clipped the hull with empty tanks.")
        if hazard and hazard["type"] == "storm":
            storm_chance = max(0.1, 0.35 - 0.08 * state.upgrades["shield"])
            if rng.random() < storm_chance:
                state.hull -= 1
                state.log.append("Ionic storm rattled the hull plating.")
        if hazard and hazard["type"] == "nebula":
            state.log.append("Nebula clouds distort your sensors.")

        if rng.random() < 0.12:
            if state.upgrades["shield"] == 0 or rng.random() < 0.6:
                state.hull -= 1
                state.log.append("Micrometeor swarm scraped the hull.")
            else:
                state.log.append("Shielding deflected micrometeor debris.")
        else:
            state.log.append("Transit clean. Engines humming.")

        if not state.pending_event:
            event_roll = rng.random()
            ambush_chance = max(0.08, 0.2 - state.reputation["pirate"] * 0.03)
            if event_roll < ambush_chance:
                state.pending_event = {
                    "type": "pirate_ambush",
                    "threat": rng.randint(1, 3),
                    "description": "Pirates surround your rig and demand tribute.",
                }
                state.log.append("Pirate ambush! They demand cargo or a fight.")
            elif event_roll < ambush_chance + 0.12:
                state.pending_event = {
                    "type": "distress_call",
                    "reward": rng.randint(6, 14),
                    "description": "A distress beacon crackles through the static.",
                }
                state.log.append("Distress call detected nearby.")
            elif event_roll < ambush_chance + 0.2:
                state.pending_event = {
                    "type": "derelict",
                    "reward": rng.randint(8, 20),
                    "description": "Derelict hull adrift, still powered.",
                }
                state.log.append("Derelict signal on passive scan.")
    elif action == "salvage":
        target_id = request.target_id
        if not target_id:
            raise HTTPException(status_code=400, detail="Missing target_id")
        anomaly = next((a for a in state.anomalies if a["id"] == target_id), None)
        if not anomaly or anomaly["collected"]:
            raise HTTPException(status_code=400, detail="Invalid salvage target")
        if anomaly["x"] != state.x or anomaly["y"] != state.y:
            raise HTTPException(status_code=400, detail="Target not in sector")

        if len(state.cargo) >= cargo_capacity(state):
            raise HTTPException(status_code=400, detail="Cargo bay full")

        roll = random.Random(state.seed + int(target_id[:8], 16)).random()
        if roll < anomaly["risk"] * 0.15:
            if state.upgrades["shield"] == 0 or rng.random() < 0.6:
                state.hull -= 1
                state.log.append("Salvage snap-back dented the hull.")
            else:
                state.log.append("Shields absorbed a salvage recoil.")

        value = anomaly["value"] + state.upgrades["scanner"] * 2
        item = create_cargo_item(anomaly["name"], value)
        state.cargo.append(item)
        anomaly["collected"] = True
        state.log.append(
            f"Secured {item['quality']} salvage: {item['name']} ({item['value']} cr)."
        )
    elif action == "trade":
        station = current_station(state)
        if not station:
            raise HTTPException(status_code=400, detail="No trade station here")
        item = request.item
        if not item:
            raise HTTPException(status_code=400, detail="Missing trade item")
        offer = offer_by_id(state, item)
        if not offer:
            raise HTTPException(status_code=400, detail="Invalid trade item")
        price_raw = offer.get("price", 0)
        if isinstance(price_raw, (int, float)):
            price = int(round(price_raw))
        else:
            raise HTTPException(status_code=400, detail="Invalid price data")
        if state.credits < price:
            raise HTTPException(status_code=400, detail="Not enough credits")

        if item == "fuel_cell":
            if state.fuel >= MAX_FUEL:
                raise HTTPException(status_code=400, detail="Fuel already full")
            state.credits -= price
            state.fuel = min(MAX_FUEL, state.fuel + 2)
            state.log.append("Traded for fuel cells.")
        elif item == "hull_patch":
            if state.hull >= MAX_HULL:
                raise HTTPException(status_code=400, detail="Hull already full")
            state.credits -= price
            state.hull = min(MAX_HULL, state.hull + 1)
            state.log.append("Installed a fresh hull patch.")
        elif item == "upgrade_engine":
            if state.upgrades["engine"] >= 3:
                raise HTTPException(status_code=400, detail="Engine already maxed")
            state.credits -= price
            state.upgrades["engine"] += 1
            state.log.append("Engine tuning unlocked a new efficiency tier.")
        elif item == "upgrade_shield":
            if state.upgrades["shield"] >= 3:
                raise HTTPException(status_code=400, detail="Shield already maxed")
            state.credits -= price
            state.upgrades["shield"] += 1
            state.log.append("Shield emitters reinforced.")
        elif item == "upgrade_scanner":
            if state.upgrades["scanner"] >= 3:
                raise HTTPException(status_code=400, detail="Scanner already maxed")
            state.credits -= price
            state.upgrades["scanner"] += 1
            state.log.append("Scanner array sharpened.")
        elif item == "upgrade_cargo":
            if state.upgrades["cargo"] >= 3:
                raise HTTPException(status_code=400, detail="Cargo already maxed")
            state.credits -= price
            state.upgrades["cargo"] += 1
            state.log.append("Cargo racks expanded.")
        adjust_reputation(state, "trader", 1)
    elif action == "sell":
        station = current_station(state)
        if not station:
            raise HTTPException(status_code=400, detail="No trade station here")
        if not state.cargo:
            raise HTTPException(status_code=400, detail="No cargo to sell")
        multiplier = market_multiplier(state)
        target_id = request.target_id or "all"
        if target_id == "all":
            total_value = sum(item["value"] for item in state.cargo)
            payout = int(round(total_value * multiplier))
            state.cargo.clear()
            state.credits += payout
            state.log.append(f"Offloaded all cargo for {payout} credits.")
        else:
            item = next((c for c in state.cargo if c["id"] == target_id), None)
            if not item:
                raise HTTPException(status_code=400, detail="Cargo item not found")
            payout = int(round(item["value"] * multiplier))
            state.cargo = [c for c in state.cargo if c["id"] != target_id]
            state.credits += payout
            state.log.append(f"Sold {item['name']} for {payout} credits.")
        adjust_reputation(state, "trader", 1)
    elif action == "refuel":
        if state.x != 0 or state.y != 0:
            raise HTTPException(status_code=400, detail="Refuel only at base")
        if state.credits < 5:
            raise HTTPException(status_code=400, detail="Not enough credits")
        if state.fuel >= MAX_FUEL:
            raise HTTPException(status_code=400, detail="Fuel already full")
        state.credits -= 5
        state.fuel = min(MAX_FUEL, state.fuel + 3)
        state.log.append("Docking bay topped off fuel reserves.")
    elif action == "repair":
        if state.x != 0 or state.y != 0:
            raise HTTPException(status_code=400, detail="Repair only at base")
        if state.credits < 8:
            raise HTTPException(status_code=400, detail="Not enough credits")
        if state.hull >= MAX_HULL:
            raise HTTPException(status_code=400, detail="Hull already full")
        state.credits -= 8
        state.hull = min(MAX_HULL, state.hull + 2)
        state.log.append("Mechanics sealed the hull fractures.")
    elif action == "fight":
        if (
            not state.pending_event
            or state.pending_event.get("type") != "pirate_ambush"
        ):
            raise HTTPException(status_code=400, detail="No active pirate threat")
        threat = int(state.pending_event.get("threat", 1))
        if rng.random() < 0.55:
            reward = threat * 6
            state.credits += reward
            state.log.append(f"Fought off pirates and looted {reward} credits.")
            adjust_reputation(state, "security", 1)
            adjust_reputation(state, "pirate", -1)
        else:
            damage = max(0, threat - state.upgrades["shield"] // 2)
            loss = min(state.credits, threat * 4)
            state.hull -= damage
            state.credits -= loss
            state.log.append("Pirates scored hits before breaking off.")
        state.pending_event = None
    elif action == "bribe":
        if (
            not state.pending_event
            or state.pending_event.get("type") != "pirate_ambush"
        ):
            raise HTTPException(status_code=400, detail="No active pirate threat")
        threat = int(state.pending_event.get("threat", 1))
        cost = threat * 8
        if state.credits < cost:
            raise HTTPException(status_code=400, detail="Not enough credits")
        state.credits -= cost
        state.pending_event = None
        adjust_reputation(state, "pirate", 1)
        adjust_reputation(state, "security", -1)
        state.log.append("Paid off the pirates. They drift away.")
    elif action == "evade":
        if (
            not state.pending_event
            or state.pending_event.get("type") != "pirate_ambush"
        ):
            raise HTTPException(status_code=400, detail="No active pirate threat")
        if state.fuel <= 0:
            raise HTTPException(status_code=400, detail="Out of fuel")
        state.fuel -= 1
        if rng.random() < 0.4:
            damage = max(0, 1 - state.upgrades["shield"] // 2)
            state.hull -= damage
            state.log.append("Evasion failed. Took a glancing hit.")
        else:
            state.log.append("Evasion successful. Pirates lost the trail.")
        state.pending_event = None
    elif action == "assist":
        if (
            not state.pending_event
            or state.pending_event.get("type") != "distress_call"
        ):
            raise HTTPException(status_code=400, detail="No distress call to assist")
        reward = int(state.pending_event.get("reward", 8))
        state.credits += reward
        adjust_reputation(state, "security", 1)
        if rng.random() < max(0.1, 0.35 - 0.1 * state.upgrades["shield"]):
            state.hull -= 1
            state.log.append("Rescue run took hull damage in the debris field.")
        state.log.append(f"Assisted the distress call and earned {reward} credits.")
        state.pending_event = None
    elif action == "board":
        if not state.pending_event or state.pending_event.get("type") != "derelict":
            raise HTTPException(status_code=400, detail="No derelict to board")
        reward = int(state.pending_event.get("reward", 10))
        if rng.random() < max(0.1, 0.3 - 0.1 * state.upgrades["shield"]):
            state.hull -= 1
            state.log.append("Boarding action caused a hull scrape.")
        if len(state.cargo) < cargo_capacity(state):
            item = create_cargo_item("Derelict Cache", reward)
            state.cargo.append(item)
            state.log.append(
                f"Recovered derelict cargo: {item['value']} credits value."
            )
        else:
            payout = int(round(reward * 0.6))
            state.credits += payout
            state.log.append(f"Cargo full. Sold off findings for {payout} credits.")
        adjust_reputation(state, "trader", 1)
        state.pending_event = None
    elif action == "ignore":
        if not state.pending_event:
            raise HTTPException(status_code=400, detail="No encounter to ignore")
        if state.pending_event.get("type") == "distress_call":
            adjust_reputation(state, "security", -1)
            state.log.append("Ignored the distress call.")
        elif state.pending_event.get("type") == "derelict":
            state.log.append("Left the derelict drifting.")
        else:
            state.log.append("Slipped away from the encounter.")
        state.pending_event = None
    else:
        raise HTTPException(status_code=400, detail="Unknown action")

    state.turn += 1
    update_status(state)
    return public_state(state, nearby=nearby)
