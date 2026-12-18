// The disposable API and its browser client share one shell environment.
exports.fixturePassword = function fixturePassword() {
  const value = process.env.SLIMTEAM_FIXTURE_PASSWORD;
  if (!value || value.length < 12 || value.length > 256) {
    throw new Error('Set SLIMTEAM_FIXTURE_PASSWORD (12–256 characters) before starting the fixture and browser. See tools/ui-check/README.md.');
  }
  return value;
};
