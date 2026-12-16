const token = location.hash.slice(1);
history.replaceState(null, "", "/start");
if (token) {
  document.forms[0].elements.token.value = token;
  document.forms[0].submit();
}
