// Copy this file to appConfig.js and replace only local placeholders.
// appConfig.js is intentionally ignored by Git.
export const APP_CONFIG = {
  // string: Small doorplate or brand name shown on the welcome screen.
  doorplateName: 'Mori & Silas',

  // string: IANA time zone used for all application date and time calculations.
  timezone: 'Asia/Shanghai',

  // string: SHA-256 hex digest for the local ritual password.
  // This front-end-only check is not authentication and must never protect real data.
  doorPasswordHash: 'REPLACE_WITH_A_LOCAL_SHA256_HEX_DIGEST',

  // string: Label shown beside the same-day remember option.
  rememberLabel: '今天记住我',

  // object: Safe static environment placeholder used by the current doorplate.
  defaultEnvironment: {
    // string: Display-only month and day text.
    dateText: '1月1日',

    // string: Display-only weekday text.
    weekday: '星期一',

    // string: Display-only time-period text.
    timePeriod: '晚上',

    // object: Static weather placeholder. No real weather API is called yet.
    weather: {
      // string: Display-only city name.
      city: '示例城市',

      // number: Current example temperature in degrees Celsius.
      temperature: 20,

      // string: Example weather condition.
      condition: '晴',

      // number: Example daily minimum temperature in degrees Celsius.
      minTemperature: 15,

      // number: Example daily maximum temperature in degrees Celsius.
      maxTemperature: 24,

      // string: Display-only update time.
      updatedAt: '20:30',

      // string: Source/status marker for the placeholder weather data.
      status: 'static',
    },
  },

  // object: Non-secret localStorage keys. Keep these stable to preserve local data.
  storageKeys: {
    // string: Stores the same-day door-pass record.
    doorPass: 'mori-silas-door-pass-v5',

    // string: Stores the most recently displayed welcome message.
    lastWelcome: 'mori-silas-last-welcome',
  },
};
