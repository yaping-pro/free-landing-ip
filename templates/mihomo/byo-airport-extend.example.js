// Profile-scoped Extend Script (Clash Verge Rev / FlClash / Mihomo JS)
// Use case: BYO-Airport front-hop + clean residential exit chaining via dialer-proxy
//
// Strict isolation contract:
// - Bind ONLY to your third-party airport Profile (do NOT place in global Merge/Script).
// - Original airport subscription file stays untouched.
// - Original VPS subscription stays untouched and uses Primary Route B pool (#1, #3, #5).
// - Secondary ALT UUIDs below connect to disjoint Route B pool (#2, #4) so one offline
//   volunteer never takes down both subscriptions at the same time.
// - Loop-free safety: NEVER insert the landing group back into `frontGroup`.
// - Fail-closed: `REJECT` is included; airport direct nodes are excluded from the clean group.

function main(config, profileName) {
  if (!config || !Array.isArray(config.proxies) || !Array.isArray(config["proxy-groups"])) {
    return config;
  }

  // Match your airport's main select group name (falls back to the first select group).
  const PREFERRED_FRONT = "SELECT_FRONT";
  let frontGroup = config["proxy-groups"].find((g) => g && g.name === PREFERRED_FRONT);
  if (!frontGroup) {
    frontGroup = config["proxy-groups"].find((g) => g && g.type === "select");
  }
  if (!frontGroup) {
    return config;
  }
  const frontName = frontGroup.name;

  // Replace placeholders with your own private values locally.
  // Never commit real tokens, hostnames, or UUIDs to Git.
  const extraNodes = [
    {
      name: "US-Clean-Home(URnetwork)",
      type: "http",
      server: "<your-urnetwork-proxy-host>",
      port: 7143, // Verify exact non-443 port from your URnetwork proxy URL
      tls: true,
      "skip-cert-verify": false,
      "dialer-proxy": frontName, // Direct to URnetwork; bypasses your VPS
    },
    {
      name: "JP-Clean-Home(ALT-Disjoint)",
      type: "vless",
      server: "your-vps.example.com",
      port: 4443,
      uuid: "00000000-0000-4000-8000-000000000001", // Dedicated ALT UUID -> pool #2/#4
      tls: true,
      servername: "your-vps.example.com",
      network: "tcp",
      udp: false,
      flow: "xtls-rprx-vision",
      "client-fingerprint": "chrome",
      "dialer-proxy": frontName,
    },
    {
      name: "KR-Clean-Home(ALT-Disjoint)",
      type: "vless",
      server: "your-vps.example.com",
      port: 4443,
      uuid: "00000000-0000-4000-8000-000000000002", // Dedicated ALT UUID -> pool #2/#4
      tls: true,
      servername: "your-vps.example.com",
      network: "tcp",
      udp: false,
      flow: "xtls-rprx-vision",
      "client-fingerprint": "chrome",
      "dialer-proxy": frontName,
    },
  ];

  // Idempotent proxy injection
  const existingNames = new Set(config.proxies.map((p) => p && p.name));
  for (const node of extraNodes) {
    if (!existingNames.has(node.name)) {
      config.proxies.push(node);
    }
  }

  // Independent fail-closed landing group (no airport direct egress mixed in)
  const landingGroupName = "Clean-Exit(Chained)";
  const landingGroup = {
    name: landingGroupName,
    type: "select",
    proxies: [
      "US-Clean-Home(URnetwork)",
      "JP-Clean-Home(ALT-Disjoint)",
      "KR-Clean-Home(ALT-Disjoint)",
      "REJECT",
    ],
  };

  const idx = config["proxy-groups"].findIndex((g) => g && g.name === landingGroupName);
  if (idx === -1) {
    config["proxy-groups"].unshift(landingGroup);
  } else {
    config["proxy-groups"][idx] = landingGroup;
  }

  return config;
}
