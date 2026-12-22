"""Masquage des secrets des configurations, côté serveur, avant affichage.

Principes :
- le masquage s'applique ligne par ligne et conserve le nombre de lignes
  (numéros de lignes et comparaisons restent exacts) ;
- seules les valeurs sensibles sont remplacées par MASK ; la structure de
  la ligne reste lisible (« enable secret 5 [masqué] ») ;
- syntaxes traitées : Cisco IOS / IOS-XE / NX-OS / ASA, Juniper (format
  hiérarchique et « set »), Huawei VRP, MikroTik RouterOS, Fortinet
  FortiOS, blocs PEM et certificats multilignes, plus une règle générique
  pour les mots-clés sensibles ;
- règle de sûreté : après masquage, toute valeur ressemblant encore à un
  secret (empreintes $1$/$5$/$6$/$8$/$9$, chiffrement Huawei %^%#,
  « ENC » FortiOS…) ou tout bloc multiligne non terminé BLOQUE la
  restitution complète du document (MaskingBlocked).

Ce module n'utilise ni Django ni la base de données : il est partagé par
le service web et le service interne de lecture des configurations.
"""

import re
from dataclasses import dataclass, field

MASK = "[masqué]"
MAX_BYTES = 5 * 1024 * 1024
MAX_LINES = 200_000


class MaskingBlocked(Exception):
    """La restitution est refusée : un format sensible n'a pas pu être traité."""


@dataclass
class MaskedDocument:
    lines: list
    masked_values: int = 0
    notes: list = field(default_factory=list)

    @property
    def text(self):
        return "\n".join(self.lines)


I = re.IGNORECASE
VALUE = r'(?P<v>"(?:[^"\\]|\\.)*"|\'[^\']*\'|[^\s;]+)'
TYPE = r"(?:\d{1,2}\s+)?"

# (motif, contexte) : le groupe nommé « v » (et « v2 ») est remplacé.
LINE_RULES = [
    # --- Cisco IOS / IOS-XE / NX-OS / ASA -------------------------------
    re.compile(r"\benable\s+(?:secret|password)\s+(?:level\s+\d+\s+)?" + TYPE + VALUE, I),
    re.compile(r"^\s*passwd\s+" + VALUE, I),
    re.compile(r"\busername\s+\S+\b.*?\b(?:password|secret)\s+" + TYPE + VALUE, I),
    re.compile(r"\bsnmp-server\s+community\s+" + VALUE, I),
    re.compile(r"\bsnmp-server\s+host\s+\S+(?:\s+(?:informs|traps|version\s+(?:1|2c|3(?:\s+(?:auth|noauth|priv))?)|vrf\s+\S+|use-vrf\s+\S+))*\s+" + VALUE, I),
    re.compile(r"\bauth\s+(?:md5|sha\S*)\s+(?:0x)?" + VALUE, I),
    re.compile(r"\bpriv\s+(?:(?:aes(?:-?\d+)?|des|3des)\s+(?:\d{3}\s+)?)?(?:0x)?(?P<v>(?!aes|des|3des)[^\s;]+)", I),
    re.compile(r"\b(?:tacacs-server|radius-server)\b.*?\bkey\s+" + TYPE + VALUE, I),
    re.compile(r"\bserver-private\s+\S+.*?\bkey\s+" + TYPE + VALUE, I),
    re.compile(r"\bkey-string\s+" + TYPE + VALUE, I),
    re.compile(r"\bip\s+ospf\s+authentication-key\s+" + TYPE + VALUE, I),
    re.compile(r"\bmessage-digest-key\s+\d+\s+md5\s+" + TYPE + VALUE, I),
    re.compile(r"\bneighbor\s+\S+\s+password\s+" + TYPE + VALUE, I),
    re.compile(r"\bcrypto\s+isakmp\s+key\s+" + TYPE + VALUE, I),
    re.compile(r"\bpre-shared-key\s+(?:(?:local|remote|address\s+\S+)\s+)?(?:ascii-text\s+|hexadecimal\s+|cipher\s+|simple\s+)?" + TYPE + VALUE, I),
    re.compile(r"\bppp\s+(?:chap|pap)\s+(?:password|sent-username\s+\S+\s+password)\s+" + TYPE + VALUE, I),
    re.compile(r"\bwpa-psk\s+(?:ascii|hex)\s+" + TYPE + VALUE, I),
    re.compile(r"\bntp\s+authentication-key\s+\d+\s+md5\s+" + VALUE, I),
    re.compile(r"\bstandby\s+(?:\d+\s+)?authentication\s+(?:md5\s+key-string\s+|text\s+)?" + TYPE + VALUE, I),
    re.compile(r"\bvrrp\s+\d+\s+authentication\s+(?:text\s+|md5\s+key-string\s+)?" + TYPE + VALUE, I),
    re.compile(r"^\s*password\s+" + TYPE + VALUE, I),
    # --- Juniper ----------------------------------------------------------
    re.compile(r"\bencrypted-password\s+" + VALUE, I),
    re.compile(r"\b(?:simple-password|hello-authentication-key|authentication-key)\s+(?!\d+\s+md5\b)" + VALUE, I),
    re.compile(r"\bset\s+snmp\s+community\s+" + VALUE, I),
    # --- Huawei VRP ---------------------------------------------------------
    re.compile(r"\b(?:irreversible-cipher|cipher)\s+" + VALUE, I),
    re.compile(r"\bsnmp-agent\s+community\s+(?:read|write)\s+(?!cipher\b)" + VALUE, I),
    re.compile(r"\bshared-key\s+(?:cipher\s+|simple\s+)?" + VALUE, I),
    re.compile(r"\bpassword\s+(?:simple|plain)\s+" + VALUE, I),
    # --- Générique ----------------------------------------------------------
    re.compile(r"\bsecret\s+" + TYPE + VALUE, I),
    re.compile(r"\b(?:password|passphrase|community)\s+"
               r"(?!(?:read|write|cipher|simple|plain|irreversible-cipher|encryption)\b)" + TYPE + VALUE, I),
]

# Lignes à ne pas confondre avec un secret (aucune valeur sensible).
SAFE_LINES = [
    re.compile(r"^\s*(?:no\s+)?service\s+password-(?:encryption|recovery)\b", I),
    re.compile(r"^\s*(?:no\s+)?(?:ip\s+)?ssh\b.*\bcipher", I),
    re.compile(r"^\s*ssh\s+(?:server|client)\b", I),
    re.compile(r"^\s*(?:no\s+)?security\s+passwords?\b", I),
    re.compile(r"^\s*key\s+(?:chain|config-key|pubkey-chain)\b", I),

]

# Paires clé=valeur (MikroTik RouterOS).
KV_RULE = re.compile(
    r"\b(?P<k>password|secret|authentication-key|wpa-pre-shared-key|wpa2-pre-shared-key|"
    r"pre-shared-key|passphrase|private-key|auth-key|enc-key|authentication-password|"
    r"encryption-password|psk|key|community|shared-secret|radius-secret)=(?P<v>\"(?:[^\"\\]|\\.)*\"?|\S+)",
    I,
)
ROUTEROS_NAME = re.compile(r"\bname=(?P<v>\"(?:[^\"\\]|\\.)*\"|\S+)", I)

# FortiOS : « set <clé> <valeur> ».
FORTI_SET = re.compile(
    r"^(?P<indent>\s*)set\s+(?P<k>password|passwd|passwd[123]|psksecret|secret|key|auth-password|"
    r"priv-password|authpasswd|privpasswd|private-key|passphrase|sso-password|ldap-password|"
    r"radius-secret|server-secret|pre-shared-key|ppk-secret|tacacs-key|auth-pwd|sae-password|"
    r"secondary-secret|tertiary-secret|psk)\s+(?P<v>.+)$",
    I,
)
FORTI_NAME = re.compile(r"^\s*set\s+name\s+(?P<v>.+)$", I)

# Valeurs ressemblant encore à un secret après masquage : blocage.
RESIDUAL = [
    re.compile(r"\$(?:1|2[aby]?|5|6|8|9|sha512|y|argon2[id]*|pbkdf2)\$[^\s\"';]{4,}"),
    re.compile(r"%\^%#|%\$%\^|@%@%"),
    re.compile(r"\bENC\s+[A-Za-z0-9+/=]{16,}"),
]

PEM_BEGIN = re.compile(r"-----BEGIN [A-Z0-9 ]+-----")
PEM_END = re.compile(r"-----END [A-Z0-9 ]+-----")
CISCO_CERT = re.compile(r"^\s*certificate\s+(?:ca\s+|self-signed\s+|rollover\s+)?\S+\s*$", I)
CISCO_KEY_STRING_BLOCK = re.compile(r"^\s*key-string\s*$", I)


def _replace_groups(match, line):
    """Remplace les groupes v/v2 d'une correspondance dans la ligne."""
    spans = [match.span(g) for g in ("v", "v2") if g in match.re.groupindex and match.group(g)]
    for start, end in sorted(spans, reverse=True):
        value = line[start:end]
        if value == MASK or value.strip("\"'") == MASK:
            continue
        quote = value[0] if value[:1] in "\"'" and value[-1:] == value[:1] and len(value) > 1 else ""
        line = line[:start] + (f"{quote}{MASK}{quote}" if quote else MASK) + line[end:]
    return line


def _apply_line_rules(line):
    count = 0
    if any(rule.search(line) for rule in SAFE_LINES):
        return line, 0
    for rule in LINE_RULES:
        position = 0
        while True:
            match = rule.search(line, position)
            if not match:
                break
            value = match.group("v") if "v" in rule.groupindex else None
            if value and value.strip("\"'") != MASK:
                before = line
                line = _replace_groups(match, line)
                if line != before:
                    count += 1
                position = match.start("v") + len(MASK)
            else:
                position = match.end()
            if position >= len(line):
                break
    # « key 7 <valeur> » (serveurs TACACS+/RADIUS), mais pas « key 1 » d'une key chain.
    km = re.match(r"^(\s*key\s+)(?:(?P<t>[0-7])\s+)?(?P<v>\S+)\s*$", line, I)
    if km and not (km.group("t") is None and km.group("v").isdigit()) and km.group("v") != MASK:
        line = line[:km.start("v")] + MASK + line[km.end("v"):]
        count += 1
    return line, count


def _mask_kv(line, section):
    count = 0

    def repl(match):
        nonlocal count
        value = match.group("v")
        if value.strip('"') == MASK:
            return match.group(0)
        count += 1
        return f"{match.group('k')}={MASK}"

    line = KV_RULE.sub(repl, line)
    if section.startswith("/snmp community"):
        def name_repl(match):
            nonlocal count
            count += 1
            return f"name={MASK}"
        line = ROUTEROS_NAME.sub(name_repl, line)
    return line, count


# Certains constructeurs permettent des qualificatifs ou plusieurs mots
# après le mot clé. Ne jamais rendre une fin de ligne ambiguë.
SENSITIVE = re.compile(
    r"\b(?:password|passwd|secret|passphrase|psk|key-string|private-key|token|"
    r"api-key|community|authentication-key|shared-key|auth-key|privacy-key|"
    r"key|cipher|irreversible-cipher|auth-password|priv-password|"
    r"snmp-server\s+(?:user|host)|snmp-agent\s+usm-user)\b(?=\s|[=:])", I)
QUOTED = re.compile(r'"(?:[^"\\]|\\.)*"')
URL_AUTH = re.compile(r"://(?:[^/\s]+@|\S*[?#])")
EXTRA = re.compile(
    r"(?i)(?:access[_-]?token|api[_-]?(?:token|key)|auth(?:entication)?[_-]?(?:code|pwd)|"
    r"bearer|credential|passw(?:or)?d|pass[_-]?phrase|secret|preshared|private[_-]?key|"
    r"psk|(?:^|[_\s-])token\b|auth[_-]?key|hmac[_-]?key|tacacs[_-]?key|radius[_-]?key|community[_-]?string|authpriv|authorization\s*:|encrypted[_-]?key|"
    r"\b(?:pwd|encryption-key|authentication-mode|privacy-mode|chap|pap|md5-password|sha-password)\b)"
)
AMBIGUOUS = re.compile(r"(?i)(?:^|\s)(?:(?:api|access|private|shared|auth|pre-shared|encrypted)[_-])?(?:token|secret|key|passw(?:or)?d|credential|psk|passphrase|pwd)"
                       r"\s*[:=]?\s*(?:[{|>]|<<\S*|\[)?\s*$")


def _indent(line):
    return line[: len(line) - len(line.lstrip())]


def mask_lines(lines):
    """Masque une liste de lignes. Lève MaskingBlocked si un doute subsiste."""
    out = []
    masked = 0
    notes = []
    state = None           # None | "pem" | "cert" | "quote"
    pem_label = None
    state_line = 0
    routeros_section = ""
    forti_snmp_indent = None
    continuation_mask = False

    for number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if len(line) > 16384:
            raise MaskingBlocked("Ligne trop longue pour un masquage fiable.")
        if URL_AUTH.search(line):
            raise MaskingBlocked("Identifiants intégrés à une URL.")
        end_marker = PEM_END.search(line)
        if end_marker and (state != "pem" and not PEM_BEGIN.search(line)):
            raise MaskingBlocked("Fin PEM isolée.")
        if state == "pem" and PEM_BEGIN.search(line):
            raise MaskingBlocked("Bloc PEM imbriqué.")
        if end_marker and line[end_marker.end():].strip() not in ("", '"', '";'):
            raise MaskingBlocked("Fin de bloc PEM ambiguë.")

        # Blocs multilignes en cours.
        if state == "pem":
            end = PEM_END.search(line)
            if end:
                if end.group() != pem_label:
                    raise MaskingBlocked("Fin PEM incompatible.")
                if line[: end.start()].strip():
                    out.append(_indent(line) + MASK + " " + line[end.start():].lstrip())
                    masked += 1
                else:
                    out.append(line)
                state = None
            else:
                out.append(_indent(line) + MASK if stripped else line)
                masked += 1
            continue
        if state == "cert":
            if stripped.lower() == "quit":
                out.append(line)
                state = None
            else:
                out.append(_indent(line) + MASK if stripped else line)
                masked += 1
            continue
        if state == "quote":
            end = re.search(r'(?<!\\)(?:\\\\)*"', line)
            if end:
                if line[end.end():].strip() not in ("", ";"):
                    raise MaskingBlocked("Fin de valeur multiligne ambiguë.")
                state = None
            out.append(_indent(line) + MASK)
            masked += 1
            continue
        if continuation_mask:
            out.append(_indent(line) + MASK if stripped else line)
            masked += 1
            continuation_mask = line.rstrip().endswith("\\")
            continue

        # Début d'un bloc PEM (éventuellement après « set private-key " »).
        begin = PEM_BEGIN.search(line)
        if begin:
            if len(PEM_BEGIN.findall(line)) != 1 or len(PEM_END.findall(line)) > 1:
                raise MaskingBlocked("Bloc PEM ambigu.")
            pem_label = begin.group().replace("BEGIN", "END", 1)
            if end_marker and end_marker.group() != pem_label:
                raise MaskingBlocked("Fin PEM incompatible.")
            if not re.fullmatch(r'\s*(?:set\s+(?:private-key|certificate)\s+)?"?', line[:begin.start()], I):
                raise MaskingBlocked("Début de bloc PEM ambigu.")
            if PEM_END.search(line, begin.end()):
                out.append(line[: begin.end()] + MASK + line[PEM_END.search(line, begin.end()).start():])
                masked += 1
                continue
            out.append(line[: begin.end()])
            state, state_line = "pem", number
            continue

        if CISCO_CERT.match(line) or CISCO_KEY_STRING_BLOCK.match(line):
            out.append(line)
            state, state_line = "cert", number
            continue

        if (SENSITIVE.search(line) or EXTRA.search(line)) and re.search(
                r"(?:<<\S*|[:=]\s*[|>][-+]?|\{\s*)$", stripped
        ) and not re.search(r"(?i)\bcommunity\s+.+\s+\{$", stripped):
            raise MaskingBlocked("Bloc sensible non reconnu.")
        if re.search(r"(?i)-{2,}\s*(?:begin|end)\b", line) or AMBIGUOUS.search(line):
            raise MaskingBlocked("Bloc sensible non reconnu.")
        if re.search(r"(?i)(?:^|\s)(?:password|secret|private-key|passphrase|shared-key)\s*[:=]?\s*$", line):
            raise MaskingBlocked("Directive sensible sans valeur identifiable.")

        # Contextes des sections RouterOS et FortiOS.
        if stripped.startswith("/") and not stripped.startswith("//"):
            routeros_section = stripped.split(" add")[0].split(" set")[0].lower()
        if re.match(r"^\s*config\s+system\s+snmp\s+community\b", line, I):
            forti_snmp_indent = len(_indent(line))
        elif forti_snmp_indent is not None and stripped == "end" and len(_indent(line)) <= forti_snmp_indent:
            forti_snmp_indent = None

        sensitive = (SENSITIVE.search(line) or EXTRA.search(line) or KV_RULE.search(line) or FORTI_SET.match(line)
                     or (routeros_section.startswith("/snmp community") and ROUTEROS_NAME.search(line))
                     or (forti_snmp_indent is not None and FORTI_NAME.match(line)))
        if sensitive:
            remainder = QUOTED.sub("", line)
            if '"' in remainder:
                if remainder.count('"') != 1:
                    raise MaskingBlocked("Valeur entre guillemets ambiguë.")
                state, state_line = "quote", number
                out.append(_indent(line) + MASK)
                masked += 1
                continue
            if stripped.endswith("\\"):
                continuation_mask = True
                out.append(_indent(line) + MASK)
                masked += 1
                continue
            if "'" in line and line.count("'") % 2:
                raise MaskingBlocked("Valeur sensible non terminée.")

        extra = EXTRA.search(line)
        if extra and extra.start() < sensitive.start():
            out.append(_indent(line) + MASK)
            masked += 1
            continue

        # FortiOS « set <secret> ... ».
        fm = FORTI_SET.match(line)
        if fm:
            value = fm.group("v").strip()
            if value.startswith('"') and (len(value) == 1 or not value.endswith('"')):
                out.append(f'{fm.group("indent")}set {fm.group("k")} "{MASK}')
                state, state_line = "quote", number
            else:
                out.append(f'{fm.group("indent")}set {fm.group("k")} {MASK}')
            masked += 1
            continue
        if forti_snmp_indent is not None:
            nm = FORTI_NAME.match(line)
            if nm:
                out.append(line[: nm.start("v")] + MASK)
                masked += 1
                continue

        # Traiter les affectations avant les mots clés contenus dans leur valeur.
        line, kv_count = _mask_kv(line, routeros_section)
        masked += kv_count
        line, count = _apply_line_rules(line)
        masked += count
        if sensitive:
            # Une directive inconnue ou une valeur partiellement traitée
            # ne doit pas laisser de fragment après le premier masque.
            if MASK in line and (count or kv_count):
                # Conserver seulement le préfixe reconnu. Un mot clé inconnu
                # avant un deuxième secret pourrait lui-même porter une valeur.
                prefix = line.split(MASK, 1)[0]
                qualifiers = prefix[sensitive.end():].strip(" =:'\"").lower().split()
                allowed = {"level", "read", "write", "cipher", "irreversible-cipher", "simple",
                           "plain", "md5", "ascii-text", "hexadecimal", "local", "remote"}
                if any(word not in allowed and not word.isdecimal() for word in qualifiers):
                    line = _indent(line) + MASK
                line = line.split(MASK, 1)[0].rstrip("\"'") + MASK
            elif not re.fullmatch(
                r"(?:no )?service password-(?:encryption|recovery)|key chain \S+|"
                r"/snmp community|config system snmp community|key \d+", stripped, I
            ):
                line = _indent(line) + MASK
                masked += 1
        out.append(line)

    if state is not None or continuation_mask:
        raise MaskingBlocked(
            f"Bloc sensible non terminé à partir de la ligne {state_line} : restitution bloquée."
        )
    for number, line in enumerate(out, start=1):
        for pattern in RESIDUAL:
            if pattern.search(line):
                raise MaskingBlocked(
                    f"Valeur sensible non reconnue ligne {number} : restitution bloquée."
                )
    return MaskedDocument(out, masked, notes)


def decode_config(raw):
    """Octets d'une configuration vers lignes de texte (refus du binaire)."""
    if raw is None:
        raise MaskingBlocked("Contenu indisponible.")
    if len(raw) > MAX_BYTES:
        raise MaskingBlocked("Configuration trop volumineuse pour être affichée.")
    if b"\x00" in raw:
        raise MaskingBlocked("Contenu binaire : restitution bloquée.")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise MaskingBlocked("Encodage non reconnu.") from None
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", text):
        raise MaskingBlocked("Caractère de contrôle.")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    if len(lines) > MAX_LINES:
        raise MaskingBlocked("Configuration trop longue pour être affichée.")
    return lines


def mask_config(raw):
    """Octets bruts -> document masqué (ou MaskingBlocked)."""
    return mask_lines(decode_config(raw))
