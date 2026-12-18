const API_BASE = "http://localhost:8000";
let activeProfile = null;

// Initialize popup on load
document.addEventListener("DOMContentLoaded", async () => {
  const userSelect = document.getElementById("userSelect");
  const statusDiv = document.getElementById("status");

  showStatus("Connecting to AI Job Agent backend...", "info");

  try {
    const response = await fetch(`${API_BASE}/api/extension/users`);
    if (!response.ok) {
      throw new Error(`Server returned ${response.status}`);
    }
    const users = await response.json();
    
    // Clear select dropdown
    userSelect.innerHTML = '<option value="">-- Choose Profile --</option>';
    
    if (users.length === 0) {
      showStatus("No candidates found in database. Seed the database first!", "error");
      return;
    }

    // Populate candidates dropdown
    users.forEach(u => {
      const opt = document.createElement("option");
      opt.value = u.id;
      opt.textContent = `${u.name} (${u.target_role || "User"})`;
      userSelect.appendChild(opt);
    });

    hideStatus();

    // Check if user previously selected a profile
    chrome.storage.local.get(["selectedUserId"], async (data) => {
      if (data.selectedUserId) {
        userSelect.value = data.selectedUserId;
        await loadProfileDetails(data.selectedUserId);
      }
    });

  } catch (error) {
    console.error("Backend connection failed:", error);
    showStatus("Could not connect to FastAPI server. Please start run_dashboard.py (port 8000).", "error");
  }

  // Handle candidate selection change
  userSelect.addEventListener("change", async (e) => {
    const userId = e.target.value;
    if (userId) {
      chrome.storage.local.set({ selectedUserId: userId });
      await loadProfileDetails(userId);
    } else {
      chrome.storage.local.remove(["selectedUserId"]);
      document.getElementById("profileCard").style.display = "none";
      document.getElementById("autofillBtn").disabled = true;
      activeProfile = null;
    }
  });

  // Handle Auto-fill Button click
  document.getElementById("autofillBtn").addEventListener("click", async () => {
    if (!activeProfile) return;

    let [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab) {
      showStatus("No active tab found.", "error");
      return;
    }

    showStatus("🪄 Injecting candidate details...", "info");

    chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: autofillFormOnPage,
      args: [activeProfile]
    }, (results) => {
      if (chrome.runtime.lastError) {
        showStatus(`Script injection failed: ${chrome.runtime.lastError.message}`, "error");
        return;
      }
      showStatus("🪄 Form filled! Submit tracking is active.", "success");
    });
  });
});

// Fetch detailed candidate profile and update UI card
async function loadProfileDetails(userId) {
  try {
    const response = await fetch(`${API_BASE}/api/extension/user/${userId}`);
    if (!response.ok) throw new Error("Failed to fetch profile");
    activeProfile = await response.json();

    // Render profile card
    document.getElementById("profileName").textContent = activeProfile.name;
    document.getElementById("profileRole").textContent = activeProfile.target_role || "Software Professional";
    
    const skillsContainer = document.getElementById("profileSkills");
    skillsContainer.innerHTML = "";
    if (activeProfile.skills && activeProfile.skills.length > 0) {
      activeProfile.skills.slice(0, 5).forEach(s => {
        const badge = document.createElement("span");
        badge.className = "skill-badge";
        badge.textContent = s;
        skillsContainer.appendChild(badge);
      });
    }

    document.getElementById("profileCard").style.display = "block";
    document.getElementById("autofillBtn").disabled = false;
    hideStatus();
  } catch (error) {
    console.error(error);
    showStatus("Error loading profile details.", "error");
  }
}

// Injected content script
function autofillFormOnPage(profile) {
  console.log("🤖 [AI Auto-Apply Helper] Filling form with profile details:", profile);

  // Define selector dictionaries
  const selectors = {
    first_name: [
      "input#first_name", "input[name='first_name']", "input[name='firstName']", 
      "input[autocomplete='given-name']", "[id*='first-name']", "[id*='first_name']"
    ],
    last_name: [
      "input#last_name", "input[name='last_name']", "input[name='lastName']", 
      "input[autocomplete='family-name']", "[id*='last-name']", "[id*='last_name']"
    ],
    email: [
      "input#email", "input[type='email']", "input[name='email']", 
      "input[autocomplete='email']", "[id*='email']"
    ],
    phone: [
      "input#phone", "input[type='tel']", "input[name='phone']", 
      "input[name='phoneNumber']", "input[autocomplete='tel']", "[id*='phone']"
    ],
    linkedin_url: [
      "input#linkedin_url", "input[name*='linkedin']", "input[placeholder*='linkedin']", 
      "[id*='linkedin']", "[name*='linkedin_url']"
    ],
    github_url: [
      "input#github_url", "input[name*='github']", "input[placeholder*='github']", 
      "[id*='github']", "[name*='github_url']"
    ],
    resume_text: [
      "textarea#resume_text", "textarea[name*='resume']", "textarea[id*='resume']", 
      "[id*='resume-text']", "textarea[placeholder*='resume']"
    ],
    cover_letter: [
      "textarea#cover_letter", "textarea[name*='cover']", "textarea[id*='cover']", 
      "textarea[name*='letter']", "[id*='cover_letter']", "textarea[placeholder*='cover']"
    ]
  };

  const filledElements = [];

  // Helper function to fill a field
  function fillField(key, val) {
    if (!val) return;
    const list = selectors[key];
    for (let sel of list) {
      const el = document.querySelector(sel);
      if (el && !el.disabled) {
        el.value = val;
        // Dispatch events so client frameworks (React, Svelte, Vue) recognize updates
        el.dispatchEvent(new Event('input', { bubbles: true }));
        el.dispatchEvent(new Event('change', { bubbles: true }));
        filledElements.push(el);
        break;
      }
    }
  }

  // Execute fills
  fillField("first_name", profile.first_name);
  fillField("last_name", profile.last_name);
  fillField("email", profile.email);
  fillField("phone", profile.phone);
  fillField("linkedin_url", profile.linkedin_url);
  fillField("github_url", profile.github_url);
  fillField("resume_text", profile.resume_text);
  fillField("cover_letter", profile.cover_letter);

  // Apply a visual green feedback pulse to filled elements
  filledElements.forEach(el => {
    const originalBg = el.style.backgroundColor;
    const originalTransition = el.style.transition;
    
    el.style.transition = "background-color 0.4s ease";
    el.style.backgroundColor = "rgba(52, 211, 153, 0.25)"; // translucent green
    
    setTimeout(() => {
      el.style.backgroundColor = originalBg;
      setTimeout(() => {
        el.style.transition = originalTransition;
      }, 400);
    }, 1200);
  });

  // Track Form Submission to Sync Back Status
  const form = document.querySelector("form");
  if (form) {
    // Prevent duplicate listeners
    if (!form.dataset.syncActive) {
      form.dataset.syncActive = "true";
      
      form.addEventListener("submit", () => {
        // Scrape active page properties
        const title = document.querySelector("h1, .app-title")?.innerText || document.title || "Software Engineer";
        
        let company = "Target Company";
        let location = "Remote";
        
        // Parse metadata on Greenhouse pages
        const subTitleEl = document.querySelector("p.text-slate-500, .company-name, .categories");
        if (subTitleEl) {
          const parts = subTitleEl.innerText.split('•');
          if (parts.length > 0) company = parts[0].trim();
          if (parts.length > 2) location = parts[2].trim();
        }

        console.log("🚀 [AI Auto-Apply Helper] Form submission detected! Syncing with backend...", {
          user_id: profile.id,
          job_title: title,
          company: company,
          location: location,
          url: window.location.href
        });

        // POST status update to local server
        fetch("http://localhost:8000/api/extension/apply", {
          method: "POST",
          headers: {
            "Content-Type": "application/json"
          },
          body: JSON.stringify({
            user_id: profile.id,
            job_title: title,
            company: company,
            location: location,
            url: window.location.href,
            status: "applied"
          })
        })
        .then(res => res.json())
        .then(data => {
          console.log("✅ [AI Auto-Apply Helper] Database status synced successfully:", data);
        })
        .catch(err => {
          console.error("❌ [AI Auto-Apply Helper] Status sync failed:", err);
        });
      });
      console.log("✅ [AI Auto-Apply Helper] Attached form submit listener successfully!");
    }
  } else {
    console.warn("⚠️ [AI Auto-Apply Helper] No form element found on the active page to bind submission listener.");
  }
}

// UI Status feedback helpers
function showStatus(text, type = "info") {
  const statusDiv = document.getElementById("status");
  statusDiv.textContent = text;
  statusDiv.className = `status-${type}`;
  statusDiv.style.display = "block";
}

function hideStatus() {
  document.getElementById("status").style.display = "none";
}
