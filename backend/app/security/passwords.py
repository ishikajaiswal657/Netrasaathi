import bcrypt

PASSWORD_MIN_LENGTH = 8
PASSWORD_POLICY_SUMMARY = (
    "Password must be at least 8 characters long and include at least one uppercase letter, "
    "one lowercase letter, one number, and one special character."
)


def get_password_policy_errors(password: str) -> list[str]:
    """Returns a list of human-readable password policy requirements that are not yet met."""
    errors: list[str] = []
    if len(password) < PASSWORD_MIN_LENGTH:
        errors.append(f"at least {PASSWORD_MIN_LENGTH} characters")
    if not any(ch.isupper() for ch in password):
        errors.append("one uppercase letter (A-Z)")
    if not any(ch.islower() for ch in password):
        errors.append("one lowercase letter (a-z)")
    if not any(ch.isdigit() for ch in password):
        errors.append("one number (0-9)")
    if not any(not ch.isalnum() and not ch.isspace() for ch in password):
        errors.append("one special character (such as !, @, #, $, %)")
    return errors


def validate_password_strength(password: str) -> str:
    """Validates password strength rules and raises ValueError with specific guidance if weak."""
    errors = get_password_policy_errors(password)
    if errors:
        raise ValueError("Password must include " + ", ".join(errors) + ".")
    return password


def hash_password(plain_password: str) -> str:
    """
    Hashes a plain text password using bcrypt with automated unique salt generation.
    Bcrypt is intentionally computationally intensive to resist offline dictionary attacks.
    """
    # Enforce bcrypt's 72-byte max length limit
    password_bytes = plain_password.encode("utf-8")[:72]
    salt = bcrypt.gensalt(rounds=12)
    hashed = bcrypt.hashpw(password_bytes, salt)
    return hashed.decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    Verifies a plain text password against a stored bcrypt hash in constant time.
    Constant time comparison prevents timing attacks.
    """
    password_bytes = plain_password.encode("utf-8")[:72]
    hash_bytes = hashed_password.encode("utf-8")
    try:
        return bcrypt.checkpw(password_bytes, hash_bytes)
    except Exception:
        # Invalid hash format or corrupt data
        return False
