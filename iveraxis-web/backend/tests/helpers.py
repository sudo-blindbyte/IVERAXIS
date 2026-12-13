PW = "correct horse battery"
SENT: list[str] = []


def signup(c, email="a@x.com", pw=PW, org="Acme"):
    return c.post("/api/auth/register", json={"name": "Asha", "org": org, "email": email, "password": pw})


def verified(c, email="a@x.com", org="Acme"):
    signup(c, email, org=org)
    token = SENT[-1].split("token=")[1]
    assert c.post("/api/auth/verify-email", json={"token": token}).status_code == 200


def login(c, pw=PW, email="a@x.com"):
    return c.post("/api/auth/login", json={"email": email, "password": pw})
