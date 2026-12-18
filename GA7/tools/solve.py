"""Answer the offline GA7 questions (1, 6, 8, 9, 11) from questions.txt made by questions.mjs.

    python solve.py questions.txt

Q10 (git history) needs no code: the commit that first added the value, its type, and revoke.
"""
import base64, csv, hashlib, hmac, io, json, math, re, sys, urllib.request

text = open(sys.argv[1], encoding="utf-8").read()

# Q1: mean diamond price for your cut and colour, rounded down
cut, color = re.search(r"cut = (.+?) and\s+color = (\w+)", text).groups()
url = "https://raw.githubusercontent.com/mwaskom/seaborn-data/master/diamonds.csv"
rows = [r for r in csv.DictReader(io.StringIO(urllib.request.urlopen(url).read().decode()))
        if r["cut"] == cut.strip() and r["color"] == color]
print("Q1", math.floor(sum(int(r["price"]) for r in rows) / len(rows)))

# Q6: Juice Shop's own flag formula (lib/utils.ts ctfFlag): HMAC-SHA1(CTF_KEY, challenge name)
key = re.search(r"CTF key (\S+)", text)[1]
for name in ("Error Handling", "Login Admin", "Forged Feedback"):
    print("Q6", f"{name}: {hmac.new(key.encode(), name.encode(), 'sha1').hexdigest()}")

# Q8: check each JWT against the policy, one reason each
secret = re.search(r"HS256 exercise key (\S+)", text)[1].encode()
iss = re.search(r"iss must equal (\S+?)\.?\s", text)[1]
aud = re.search(r"aud must equal (\S+?)\.?\s", text)[1]
now = int(re.search(r"Unix time (\d+)", text)[1])
dec = lambda s: json.loads(base64.urlsafe_b64decode(s + "=" * (-len(s) % 4)))
reasons = []
for tok in re.findall(r"eyJ[\w-]+\.[\w-]+\.[\w-]*", text):
    h, p, s = tok.split(".")
    H, P = dec(h), dec(p)
    sig = base64.urlsafe_b64encode(hmac.new(secret, f"{h}.{p}".encode(), "sha256").digest()).rstrip(b"=").decode()
    reasons.append("alg_none" if H.get("alg") == "none" else "bad_signature" if sig != s else
                   "wrong_issuer" if P.get("iss") != iss else "wrong_audience" if P.get("aud") != aud else
                   "missing_exp" if "exp" not in P else "expired" if P["exp"] <= now else
                   "not_yet_valid" if P.get("nbf", 0) > now else "valid")
print("Q8", " ".join(reasons))

# Q9: CVSS 3.1 base score for the vector you read off the table (edit to match yours)
W = {"AV": {"N": .85, "A": .62, "L": .55, "P": .2}, "AC": {"L": .77, "H": .44}, "UI": {"N": .85, "R": .62},
     "CIA": {"H": .56, "L": .22, "N": 0}}
def cvss(vec):
    m = dict(x.split(":") for x in vec.split("/")[1:])
    changed = m["S"] == "C"
    pr = {"N": .85, "L": .68 if changed else .62, "H": .5 if changed else .27}[m["PR"]]
    iss_ = 1 - math.prod(1 - W["CIA"][m[k]] for k in "CIA")
    imp = 7.52 * (iss_ - .029) - 3.25 * (iss_ - .02) ** 15 if changed else 6.42 * iss_
    exp = 8.22 * W["AV"][m["AV"]] * W["AC"][m["AC"]] * pr * W["UI"][m["UI"]]
    up = lambda x: (lambda i: i / 100000 if i % 10000 == 0 else (i // 10000 + 1) / 10)(round(x * 100000))
    return 0 if imp <= 0 else up(min((1.08 if changed else 1) * (imp + exp), 10))
vec = sys.argv[2] if len(sys.argv) > 2 else None
if vec:
    sc = cvss(vec)
    print("Q9", vec, sc, "None" if sc == 0 else "Low" if sc < 4 else "Medium" if sc < 7 else "High" if sc < 9 else "Critical")

# Q11: the tool whose fingerprint no longer matches
tools = json.loads(text[text.index('{\n "tools"'):text.index("Changed tool name")])["tools"]
approved = dict(re.findall(r"(\w+) ([0-9a-f]{64})", text))
for t in tools:
    fp = hashlib.sha256(json.dumps(t, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
    if approved.get(t["name"]) != fp:
        print("Q11", t["name"], "required:", t["inputSchema"].get("required"), fp)
