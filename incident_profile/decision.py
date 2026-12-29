"""
Decision support module for incident management
-> only suggests agencies and assess priority to be notified based on the incident profile
"""

def assess_priority(detected, severity, level, fire, smoke, overturn, review_flags=()):
    #Apply the priority hierarchy and preserve any uncertainty flags
    flags = list(review_flags)
    if detected is not True:
        flags.append("Accident not established")
    if severity not in ("Moderate", "Severe"):
        flags.append("Severity outside the two-class model")
    if level not in ("None", "Partial", "Major"):
        flags.append("Obstruction unavailable")
    for name, value in (("fire", fire), ("smoke", smoke), ("overturn", overturn)):
        if type(value) is not bool:
            flags.append(f"Unknown {name} status")

    priority = None
    reason = "Manual assessment required"
    hazard = fire is True or smoke is True
    if not flags:
        if severity == "Severe" or hazard:
            priority = "High"
            reason = ", ".join(
                k
                for k, v in (
                    ("Severe accident", severity == "Severe"),
                    ("Fire", fire),
                    ("Smoke", smoke),
                )
                if v
            )
        elif level == "Major":
            priority, reason = "Medium", "Moderate accident with major obstruction"
        else:
            priority, reason = "Low", "Moderate accident with no or partial obstruction"

    return priority, reason, flags


def recommend_agencies(detected, severity, level, fire, smoke, overturn):
    #Evaluate each trigger independently and separate conditional suggestions
    agencies = {}
    conditional = {}
    if detected is True:

        def add(agency, why):
            agencies.setdefault(agency, []).append(why)

        add("PDRM", "Secure and investigate the accident scene")
        if level == "Major":
            add("PDRM", "Manage major traffic obstruction")
        if severity == "Severe":
            add("BOMBA", "Severe accident may require rescue")
            add("MOH", "Severe accident may involve serious injuries")
        if overturn is True:
            for agency in ("PDRM", "BOMBA", "MOH"):
                add(agency, "Overturned vehicle")
        if fire is True:
            add("BOMBA", "Visible fire")
        if smoke is True:
            add("BOMBA", "Visible smoke")
        if level == "Major" and "BOMBA" not in agencies:
            conditional["BOMBA"] = (
                "Must assess rescue needs for major obstruction"
            )
    recommended = [
        {"agency": name, "reason": "; ".join(reasons)}
        for name, reasons in agencies.items()
    ]
    pending = [{"agency": name, "reason": reason} for name, reason in conditional.items()]
    return recommended, pending