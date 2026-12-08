module.exports = {
  testEnvironment: "node",
  testMatch: ["<rootDir>/tests/unit/frontend/**/*.test.ts"],
  restoreMocks: true,
  transform: {
    "^.+\\.ts$": ["@swc/jest", { jsc: { parser: { syntax: "typescript" } } }],
  },
};
