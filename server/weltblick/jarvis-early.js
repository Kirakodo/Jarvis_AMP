// Vor dem Start des Globus: Deutsch, kein Begruessungsfenster, kein Geschichten-Hinweis
try {
  localStorage.setItem('gev:locale:v1', 'de');
  localStorage.setItem('gevStoriesPopSeen', '1');
  localStorage.setItem('gev:first-run-mission:v1', 'suppressed');
} catch (e) {}
document.documentElement.lang = 'de';
