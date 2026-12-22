"""Navigation principale, construite selon les permissions du compte.

Architecture extensible : chaque module (aujourd'hui le module technique
NOC) déclare ses sections. Les futurs modules départementaux du
référentiel NetInsight (Commercial, Finance, Audit, Direction, Support,
SOC, Achats, Régulation, Projets) s'ajouteront à MODULES avec leurs
propres permissions ; une section sans entrée accessible n'est jamais
affichée (aucun menu vide).
"""

from dataclasses import dataclass, field

from django.urls import reverse


@dataclass
class NavItem:
    label: str
    url_name: str
    icon: str
    perm: str = ""
    staff_only: bool = False
    description: str = ""
    match: tuple = ()

    def allowed(self, user):
        if self.staff_only and not user.is_staff:
            return False
        return not self.perm or user.has_perm(self.perm)


@dataclass
class NavSection:
    label: str
    icon: str
    items: list = field(default_factory=list)
    url_name: str = ""
    perm: str = ""
    match: tuple = ()


NOC_MODULE = [
    NavSection("Tableau de bord", icon="house", url_name="dashboard", match=("dashboard",)),
    NavSection("Équipements", icon="layers", match=("devices",), items=[
        NavItem("Inventaire", "devices:list", icon="list", perm="devices.view_device",
                description="Liste filtrable de tous les équipements"),
        NavItem("Analyse par zone", "devices:zones", icon="map-pinned", perm="devices.view_device",
                description="Régions, sites et équipements"),
        NavItem("Anomalies", "devices:anomalies", icon="triangle-alert", perm="integrations.view_syncanomaly",
                description="Anomalies détectées par la synchronisation"),
    ]),
    NavSection("Sauvegardes", icon="database", url_name="devices:backups",
               perm="integrations.view_oxidizednode", match=("backups",)),
    NavSection("Changements", icon="arrow-right-left", match=("changes", "configurations", "operators"), items=[
        NavItem("Journal des changements", "configurations:changes", icon="history",
                perm="configurations.view_configversion", description="Toutes les modifications détectées"),
        NavItem("Recherche dans les configurations", "configurations:search", icon="file-search",
                perm="configurations.search_config", description="IP, client, VLAN, interface…"),
        NavItem("Connexions réseau", "audit:network_connections", icon="network",
                perm="audit.view_deviceaccessevent", description="Sessions et commandes sur les équipements"),
        NavItem("Intervenants", "audit:operators", icon="users", perm="audit.view_operator",
                description="Activité des agents et ingénieurs"),
    ]),
    NavSection("Audit", icon="shield-check", match=("audit",), items=[
        NavItem("Changements à justifier", "audit:reviews", icon="clipboard-check",
                perm="audit.view_changereview", description="Justifications et validations"),
        NavItem("Fenêtres de maintenance", "audit:windows", icon="calendar-clock",
                perm="audit.view_maintenancewindow", description="Fenêtres par site ou région"),
        NavItem("Journal d'audit", "audit:journal", icon="scroll-text", perm="audit.view_auditevent",
                description="Actions réalisées sur le portail"),
        NavItem("Connexions au portail", "audit:connections", icon="log-in", perm="audit.view_auditevent",
                description="Connexions, échecs et verrouillages"),
    ]),
    NavSection("Administration", icon="settings", match=("administration",), items=[
        NavItem("Utilisateurs", "accounts:users", icon="user-cog", perm="accounts.manage_users",
                description="Comptes, profils et périmètres"),
        NavItem("Synchronisations", "integrations:runs", icon="refresh-cw", perm="integrations.view_syncrun",
                description="Exécutions et état des sources"),
        NavItem("Paramètres", "core:settings", icon="sliders-horizontal", perm="core.change_portalsetting",
                description="Horaires ouvrés et attribution"),
        NavItem("Administration technique", "admin:index", icon="wrench", staff_only=True,
                description="Django Admin (lecture seule des données importées)"),
    ]),
]

MODULES = [("noc", "Technique (NOC)", NOC_MODULE)]


def build_navigation(user, active=""):
    sections = []
    for _code, _label, module in MODULES:
        for section in module:
            if section.items:
                items = [
                    {"label": i.label, "url": reverse(i.url_name), "icon": i.icon, "description": i.description}
                    for i in section.items if i.allowed(user)
                ]
                if not items:
                    continue
                sections.append({"label": section.label, "icon": section.icon, "items": items,
                                 "active": active in section.match})
            elif not section.perm or user.has_perm(section.perm):
                sections.append({"label": section.label, "icon": section.icon, "url": reverse(section.url_name),
                                 "items": [], "active": active in section.match})
    return sections
