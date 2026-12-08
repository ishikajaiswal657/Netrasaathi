export interface PasswordRequirementCheck {
  id: 'length' | 'uppercase' | 'lowercase' | 'digit' | 'special';
  label: string;
  met: boolean;
}

export interface PasswordValidationResult {
  valid: boolean;
  score: number;
  strengthLabel: 'Empty' | 'Weak' | 'Fair' | 'Good' | 'Strong';
  checks: PasswordRequirementCheck[];
  unmetLabels: string[];
  errorMessage: string | null;
}

export const PASSWORD_MIN_LENGTH = 8;

export function validatePasswordStrength(password: string): PasswordValidationResult {
  const checks: PasswordRequirementCheck[] = [
    {
      id: 'length',
      label: `At least ${PASSWORD_MIN_LENGTH} characters`,
      met: password.length >= PASSWORD_MIN_LENGTH,
    },
    {
      id: 'uppercase',
      label: 'One uppercase letter (A-Z)',
      met: /[A-Z]/.test(password),
    },
    {
      id: 'lowercase',
      label: 'One lowercase letter (a-z)',
      met: /[a-z]/.test(password),
    },
    {
      id: 'digit',
      label: 'One number (0-9)',
      met: /[0-9]/.test(password),
    },
    {
      id: 'special',
      label: 'One special character (!@#$%^&*)',
      met: /[^A-Za-z0-9\s]/.test(password),
    },
  ];

  const score = checks.filter((c) => c.met).length;
  const unmetLabels = checks.filter((c) => !c.met).map((c) => c.label.toLowerCase());
  const valid = unmetLabels.length === 0;

  let strengthLabel: PasswordValidationResult['strengthLabel'] = 'Empty';
  if (password.length > 0) {
    if (score <= 2) strengthLabel = 'Weak';
    else if (score === 3) strengthLabel = 'Fair';
    else if (score === 4) strengthLabel = 'Good';
    else strengthLabel = 'Strong';
  }

  return {
    valid,
    score,
    strengthLabel,
    checks,
    unmetLabels,
    errorMessage: valid ? null : `Password must include ${unmetLabels.join(', ')}.`,
  };
}
