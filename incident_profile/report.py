"""
Fuse one incident into a frontend-ready Python dictionary
"""

import json

if __package__:
    from .decision import assess_priority, recommend_agencies
else:
    from decision import assess_priority, recommend_agencies


def incident_profile(
    event,
    obstruction,
    *,
    severity,
    fire,
    smoke,
    overturn,
    confidence=None,
    review_flags=(),
):
    #use None for unknown indicators, False for known negatives
    scores = confidence or {}
    vehicles = []
    for vehicle in event["vehicles"]:
        label = vehicle.get("label") or vehicle.get("type")
        if not label:
            raise ValueError("Expected a vehicle label or type")
        vehicles.append({**vehicle, "label": label})
    detected = event["detected"]
    severity = "Severe" if severity == "High" else severity
    level = obstruction.get("level")

    if isinstance(level, str):
        level = level.strip().title()

    review_flags = list(review_flags)

    if obstruction.get("geometry_review_required"):
        review_flags.append("Verify estimated lane geometry")

    if obstruction.get("limited_observation"):
        review_flags.append("Insufficient vehicle observations")

    if obstruction.get("low_demand_warning"):
        review_flags.append("Insufficient traffic demand")

    priority, reason, flags = assess_priority(
        detected, severity, level, fire, smoke, overturn, review_flags
    )
    recommended, conditional = recommend_agencies(
        detected, severity, level, fire, smoke, overturn
    )

    lanes = obstruction.get("lanes")
    total = len(lanes) if isinstance(lanes, dict) else obstruction.get("total_lanes")
    rule = obstruction.get("rule")
    justification = obstruction.get("justification")
    
    if isinstance(rule, str) and " " in rule and not justification:
        justification, rule = rule, None

    traffic = {
        **obstruction,
        "level": level,
        "blocked_lanes": obstruction.get("blocked_lanes"),
        "total_lanes": total,
        "lanes": lanes,
        "queue_length": obstruction.get("queue_length"),
        "obstruction_ratio": obstruction.get("obstruction_ratio"),
        "justification": justification,
        "rule": rule,
    }
    profile = {
        "incident_id": event["incident_id"],
        "camera_id": event["camera_id"],
        "location": event["location"],
        "timestamp": event["timestamp"],
        "vehicles": {
            "count": len(vehicles),
            "types": [v["label"] for v in vehicles],
            "details": vehicles,
        },
        "accident_detection": {
            "detected": detected,
            "alert": event.get("alert"),
            "confidence": scores.get("accident_detection", scores.get("accident")),
        },
        "severity": {
            "level": severity,
            "confidence": scores.get("severity"),
            "vehicle_overturn": overturn,
        },
        "obstruction": traffic,
        "fire_smoke": {
            "fire_detected": fire,
            "fire_confidence": scores.get("fire"),
            "smoke_detected": smoke,
            "smoke_confidence": scores.get("smoke"),
        },
        "decision_support": {
            "priority": priority,
            "priority_reason": reason,
            "recommended_agencies": recommended,
            "conditional_agencies": conditional,
        },
        "verification": {
            "status": "Pending",
            "verified_by": None,
            "verified_at": None,
            "remarks": None,
            "review_flags": flags,
        },
    }

    alert = event.get("alert")
    if alert is not None and not alert.get("involvement_confirmed", False):
        profile["vehicles"]["count"] = None

    #reject invalid num values b4 sending response to browser
    json.dumps(profile, allow_nan=False)

    #return report dict for further processing
    return profile