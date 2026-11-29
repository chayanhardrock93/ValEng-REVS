async function clipActiveRegistryPage(
  assignmentRef,
  apiToken = "",
  apiBaseUrl = "http://127.0.0.1:8000"
) {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const [{ result }] = await chrome.scripting.executeScript({
    target: { tabId: tab.id },
    func: () => ({
      sourceUrl: window.location.href,
      capturedAtUtc: new Date().toISOString(),
      rawVisibleText: document.body.innerText.slice(0, 8000),
    }),
  });

  const headers = { "Content-Type": "application/json" };
  if (apiToken) {
    headers["Authorization"] = `Bearer ${apiToken}`;
  }

  const response = await fetch(`${apiBaseUrl}/api/v1/ingest/registry-clip`, {
    method: "POST",
    headers,
    body: JSON.stringify({ assignment_ref: assignmentRef, ...result }),
  });
  return response.json();
}
