// The address and public key of each Supabase project.
// These keys are meant to be public: the access rules in the database protect the data.
const PROJECTS = {
  // Supabase's standard values for a project on your own PC
  local: { url: "http://127.0.0.1:54321", key: "sb_publishable_ACJWlzQHlZjBrEguHvfOxg_3BJgxAaH" },
  online: { url: "https://YOUR-PROJECT.supabase.co", key: "sb_publishable_YOUR-KEY" },
};

// Write "local" here to use the database on your PC. Start the worker the same way (see README).
const { url, key } = PROJECTS.online;
export const SUPABASE_URL = url;
export const SUPABASE_KEY = key;
