"""Spécifications de graphiques transmises au navigateur (données agrégées uniquement)."""

from django.urls import reverse


def bar(labels, values, label="", tone="primary", horizontal=False, links=None, unit="", category=""):
    return {"type": "bar", "labels": list(labels), "horizontal": horizontal, "unit": unit,
            "categoryLabel": category or "Libellé",
            "datasets": [{"label": label, "data": list(values), "tone": tone}], "links": links}


def stacked(labels, series, unit="", category=""):
    return {"type": "bar", "labels": list(labels), "stacked": True, "unit": unit, "categoryLabel": category,
            "datasets": [{"label": name, "data": list(data), "tone": tone} for name, data, tone in series]}


def doughnut(labels, values, tones, unit="", category=""):
    return {"type": "doughnut", "labels": list(labels), "unit": unit, "categoryLabel": category,
            "datasets": [{"label": "Équipements", "data": list(values), "tones": list(tones)}]}


def top(rows, url_name=None, label="Changements", unit="changements", category=""):
    links = [reverse(url_name, args=[r["id"]]) if url_name and r["id"] else None for r in rows] if url_name else None
    return bar([r["label"] for r in rows], [r["value"] for r in rows], label, horizontal=True,
               links=links, unit=unit, category=category)


def dashboard_specs(data):
    charts = data["charts"]
    hours = charts["hours"]
    in_hours = hours["working"]
    off_hours = [total - inside for total, inside in zip(hours["values"], in_hours)]
    success, failure = data["oxidized_success"], data["oxidized_failure"]
    outcomes = doughnut(["Réussies", "En échec"], [success, failure],
                        ["success", "danger"], category="Résultat")
    outcomes["hideLegend"] = True
    outcomes["datasets"][0]["label"] = "Collectes"
    if success + failure:
        outcomes["center"] = round(100 * success / (success + failure), 2)
    daily = charts["changes_per_day"]
    monthly = bool(daily["labels"] and len(daily["labels"][0]) > 5)
    category = {"24h": "Heure", "aujourdhui": "Heure", "90j": "Début de semaine"}.get(
        data["period"].key, "Mois" if monthly else "Jour")
    operators = data["operators"]
    specs = {
        "operators": bar([r["attribution__operator__display_name"] for r in operators],
                         [r["n"] for r in operators], "Confirmées", horizontal=True),
        "interventions": bar(list(data["intervention_hours"]), list(data["intervention_hours"].values()), "Confirmées"),
        "outcomes": outcomes,
        "changes_per_day": bar(charts["changes_per_day"]["labels"], charts["changes_per_day"]["values"],
                               "Changements", unit="changements", category=category),
        "collections": stacked(charts["collections"]["labels"], [
            ("Réussies", charts["collections"]["success"], "primary"),
            ("En échec", charts["collections"]["failure"], "danger"),
        ], unit="collectes", category="Jour"),
        "status": doughnut(charts["status"]["labels"], charts["status"]["values"],
                           [f"status:{k}" for k in charts["status"]["keys"]], unit="équipements",
                           category="Statut"),
        "top_devices": top(charts["top_devices"], "devices:detail", category="Équipement"),
        "by_manufacturer": top(charts["by_manufacturer"], category="Constructeur"),
        "by_site": top(charts["by_site"], "devices:site", category="Site"),
        "by_region": top(charts["by_region"], "devices:region", category="Région"),
        "hours": stacked(hours["labels"], [("Heures ouvrées", in_hours, "primary"),
                                           ("Hors horaires", off_hours, "accent")],
                         unit="changements", category="Heure"),
        "weekdays": bar(charts["weekdays"]["labels"], charts["weekdays"]["values"], "Changements",
                        unit="changements", category="Jour"),
    }

    for name, spec in specs.items():
        enabled = data["has_git"]
        if name in ("outcomes", "collections"):
            enabled = data["has_ox"]
        elif name == "status":
            enabled = data["has_inventory"]
        elif name in ("operators", "interventions"):
            enabled = enabled and data["has_logs"]
        if not enabled:
            spec.update(unavailable=True, labels=[], links=None)
            spec.pop("center", None)
            for series in spec["datasets"]:
                series["data"] = []
    return visible_specs(specs)


def visible_specs(specs):
    """Une base fictive ne devient pas réelle en désactivant DEMO_MODE."""
    from django.conf import settings
    from integrations.models import SyncRun

    if (not settings.DEMO_MODE or settings.APP_ENV == "production") and SyncRun.objects.filter(is_demo=True).exists():
        for spec in specs.values():
            spec.update(unavailable=True, labels=[], links=None)
            spec.pop("center", None)
            for series in spec["datasets"]:
                series["data"] = []
    return specs
