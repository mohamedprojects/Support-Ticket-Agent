// The pages use the database on your own PC, unless js/online.js exists.
// To use an online project, copy js/online.example.js to js/online.js and fill it in. Git ignores that file.
// Start the worker for the same database (see README).

// Supabase's standard values for a project on your own PC
const LOCAL = { url: "http://127.0.0.1:54321", key: "sb_publishable_ACJWlzQHlZjBrEguHvfOxg_3BJgxAaH" };

// A missing file shows one 404 line in the browser's console: that is normal
const online = await import("./online.js").catch(() => null);

export const { url: SUPABASE_URL, key: SUPABASE_KEY } = online?.USE_ONLINE ? online : LOCAL;
