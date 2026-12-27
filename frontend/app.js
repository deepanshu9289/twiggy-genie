import { readSSE } from "/ui/stream.js";

const $=id=>document.getElementById(id);
const root="/api/agent/conversations";
const state={token:null, generation:0, authMode:"login", loading:false, busy:false, cid:null, conversations:[], offset:0, pending:null, controller:null, turns:new Map()};
class UIError extends Error {}
const show=(id,on)=>{$(id).hidden=!on;};
const setText=(id,text)=>{$(id).textContent=text;};
const node=(tag,cls,text)=>{const el=document.createElement(tag); if(cls)el.className=cls; if(text!==undefined)el.textContent=text; return el;};
const validId=id=>typeof id==="string" && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(id);
const pathFor=id=>{if(!validId(id))throw new UIError("Invalid conversation reference.");return root+"/"+encodeURIComponent(id);};
const canUse=epoch=>epoch===state.generation && !!state.token;
const notice=text=>{setText("notice",text);show("notice",!!text);};
const safeError=error=>error instanceof UIError?error.message:"Unable to connect. Please try again.";
const statusMessage=status=>({400:"The request could not be accepted.",401:"Your session has expired. Please sign in again.",403:"Access denied.",404:"The requested content is unavailable.",409:"The request conflicts with existing activity.",422:"Please check the supplied information.",429:"Too many requests. Please wait.",503:"The service is temporarily unavailable."}[status]||"Unable to complete the request.");

async function api(path,{method="GET",body,form,auth=true,signal}={}) {
  const epoch=state.generation;
  const headers={Accept:"application/json"};
  if(path.startsWith("/ui/session/"))headers["X-Twiggy-Browser"]="1";
  if(auth) { if(!state.token)throw new UIError("Please sign in first."); headers.Authorization="Bearer "+state.token; }
  let payload;
  if(form) payload=new URLSearchParams(form);
  else if(body!==undefined) {headers["Content-Type"]="application/json";payload=JSON.stringify(body);}
  const result=await fetch(path,{method,headers,body:payload,signal,cache:"no-store",credentials:"same-origin",redirect:"error"});
  if(epoch!==state.generation)throw new UIError("Session changed.");
  if(!result.ok) {
    if (result.status === 401) {

    if ((path === "/auth/login" || path === "/ui/session/login") && !auth) {
        throw new UIError(
            "Invalid email or password. If you don't have an account, please create one first."
        );
    }

    if (auth) {
        signOut(
            "Your session has expired. Please sign in again."
        );
    }
}
    if((path==="/auth/register"||path==="/auth/register/verify")&&result.status===409)throw new UIError("This email is already registered. Please sign in.");
    if(path==="/auth/register"&&result.status===503)throw new UIError("Verification email could not be sent. Check the email service configuration or try again later.");
    if(path==="/auth/register"&&result.status===429)throw new UIError("Too many verification requests. Wait before starting registration again.");
    if(path==="/auth/register/verify"&&result.status===400)throw new UIError("Invalid or expired verification code. Check your email or start again.");
    if(path==="/auth/register/verify"&&result.status===429)throw new UIError("Too many incorrect codes. Start registration again.");
    if(path==="/auth/account/delete"&&result.status===403)throw new UIError("Current password is incorrect.");
    if(path==="/auth/account/delete"&&result.status===409)throw new UIError("Deletion blocked. Finish active orders and resolve ongoing or uncertain AI operations, then try again.");
    if(path==="/auth/account/delete"&&result.status===429)throw new UIError("Too many attempts. Try again in 15 minutes.");
    if(path==="/auth/account/delete"&&result.status>=500)throw new UIError("Deletion could not be confirmed. Sign out and check whether your account still exists before trying again.");
    throw new UIError(statusMessage(result.status));
  }
  return result.json();
}

// TWIGGY PASSWORD UI START
function passwordRequirements(value){
  return [value.length>=8&&value.length<=128,/[A-Z]/.test(value),/[a-z]/.test(value),/[0-9]/.test(value),
    /[\x21-\x2f\x3a-\x40\x5b-\x60\x7b-\x7e]/.test(value)];
}
function updatePasswordFeedback(){
  const checks=passwordRequirements($("password").value);
  const rules=$("password-rules").querySelectorAll("li");
  for(let i=0;i<rules.length;i++){
    rules[i].classList.toggle("met",checks[i]);
    rules[i].querySelector(".rule-indicator").textContent=checks[i]?"✓":"○";
  }
}
function setPasswordVisible(visible){
  $("password").type=visible?"text":"password";
  $("password-toggle").setAttribute("aria-pressed",String(visible));
  $("password-toggle").setAttribute("aria-label",visible?"Hide password":"Show password");
  $("password-toggle").title=visible?"Hide password":"Show password";
}
// TWIGGY PASSWORD UI END
$("password-toggle").addEventListener("click",()=>setPasswordVisible($("password").type==="password"));
$("password").addEventListener("input",updatePasswordFeedback);

// TWIGGY VERIFIED REGISTRATION START
let registrationChallenge=null;
function validRegistrationChallenge(reply){
  return reply?.status==="verification_required" &&
    typeof reply.challenge_id==="string" && /^[A-Za-z0-9_-]{43}$/.test(reply.challenge_id) &&
    Number.isSafeInteger(reply.expires_in) && reply.expires_in>0 && reply.expires_in<=600;
}
function validRegistrationCode(code){return typeof code==="string"&&/^[0-9]{6}$/.test(code);}
// TWIGGY VERIFIED REGISTRATION END
function setMode(mode) {
  state.authMode=mode;const register=mode==="register",verify=mode==="verify";
  if(!verify)registrationChallenge=null;
  setText("auth-title",verify?"Verify your email":register?"Create your account":"Welcome back");
  setText("auth-subtitle",verify?"Enter the six-digit code sent to your email. It expires in 10 minutes.":register?"Start discovering food with your own Genie.":"Sign in to continue to your Genie.");
  setText("auth-submit",verify?"Verify email →":register?"Send verification code →":"Sign in →");
  setText("auth-switch-label",verify?"Need a new code?":register?"Already registered?":"New to Twiggy Genie?");
  setText("auth-switch",verify?"Start registration again":register?"Sign in":"Create an account");
  show("name-row",register);$("full-name").required=register;
  show("password-row",!verify);$("password").required=!verify;$("password").disabled=verify;
  $("email").readOnly=verify;
  show("verification-row",verify);$("verification-code").required=verify;$("verification-code").disabled=!verify;
  $("verification-code").value="";$("password").value="";
  $("password").autocomplete=register?"new-password":"current-password";$("password").minLength=register?8:1;
  show("password-rules",register);setPasswordVisible(false);updatePasswordFeedback();
  show("auth-error",false);show("auth-success",false);
}
function lockControls() {
  const lock=state.busy||state.loading||!!state.pending;
  $("send").disabled=lock; $("message-input").disabled=lock;
  $("new-chat").disabled=lock; $("rename").disabled=lock;
  $("more-conversations").disabled=lock;
  for(const button of $("conversations").querySelectorAll("button")) button.disabled=lock;
  for(const button of document.querySelectorAll("[data-section]"))button.disabled=lock;
  show("reconnect",!state.busy&&!state.loading&&!!state.pending);
  if(typeof liveCartControls==="function")liveCartControls();
  if(typeof voiceControls==="function")voiceControls(lock);
}
function signOut(message="",revoke=true) {
  state.generation++; state.controller?.abort(); stopOrderFeed(); stopAllVoice(true);
  state.token=null; state.customerId=null; resetLiveCart(); ui20StopTracking(); ui20CloseCheckout(); state.cid=null; state.busy=false;state.loading=false;state.pending=null;state.controller=null;
  state.conversations=[];state.offset=0;state.turns.clear();
  showChatView();
  $("messages").replaceChildren();$("conversations").replaceChildren();$("message-input").value="";
  $("password").value="";$("full-name").value="";$("email").value="";
  setText("account-name","");setText("avatar","G");setText("conversation-title","Your Genie");
  resetSidebar();
  renameTarget=null;
  if($("rename-dialog").open)$("rename-dialog").close();
  show("workspace",false);show("auth-view",true);notice("");show("stream-status",false);show("welcome",true);
  setMode("login");setText("auth-error",message);show("auth-error",!!message);
  lockControls();
  if(revoke)void revokeBrowserLogin();
}
$("auth-switch").addEventListener("click",()=>setMode(state.authMode==="login"||state.authMode==="verify"?"register":"login"));
async function finishBrowserSignIn(token,epoch){
  if(epoch!==state.generation)return;
    if(!token||typeof token.access_token!=="string"||!token.access_token||token.token_type?.toLowerCase()!=="bearer")throw new UIError("Login response could not be verified.");
    state.token=token.access_token;
    const customer=await api("/auth/me");
    if(!canUse(epoch))return;
    if(!customer||typeof customer.full_name!=="string"||typeof customer.id!=="string"||!customer.id)throw new UIError("Unable to verify your account.");
    state.customerId=customer.id;
    setText("account-name",customer.full_name);setText("avatar",customer.full_name.trim().charAt(0).toUpperCase()||"G");
    $("password").value="";$("full-name").value="";$("email").value="";
    show("auth-view",false);show("workspace",true);
    state.loading=true;lockControls();
    try{await loadConversations(true)}catch(error){if(canUse(epoch))notice(safeError(error));}
    finally{if(canUse(epoch)){state.loading=false;lockControls();}}
    if(canUse(epoch))await openPanel("dashboard");
}
// TWIGGY BROWSER SESSION START
let browserLogoutPromise=null;
function revokeBrowserLogin(){
  if(browserLogoutPromise)return browserLogoutPromise;
  const epoch=state.generation;
  browserLogoutPromise=fetch("/ui/session/logout",{method:"POST",
    headers:{"X-Twiggy-Browser":"1",Accept:"application/json"},
    credentials:"same-origin",cache:"no-store",redirect:"error"}).then(response=>{
      if(!response.ok)throw new UIError("Sign-out could not be confirmed.");
      return true;
    }).catch(()=>{
      if(epoch===state.generation){
        setText("auth-error","Server sign-out could not be confirmed. Clear this site's cookies before leaving a shared device, or sign in and try again.");
        show("auth-error",true);
      }
      return false;
    }).finally(()=>{browserLogoutPromise=null;});
  return browserLogoutPromise;
}

async function restoreBrowserSession(){
  const epoch=state.generation;
  $("auth-submit").disabled=true;$("auth-switch").disabled=true;
  try{
    const response=await fetch("/ui/session/restore",{method:"POST",
      headers:{"X-Twiggy-Browser":"1",Accept:"application/json"},
      credentials:"same-origin",cache:"no-store",redirect:"error"});
    if(epoch!==state.generation||response.status===401)return;
    if(!response.ok)throw new UIError("Session could not be restored. Please sign in.");
    await finishBrowserSignIn(await response.json(),epoch);
  }catch(error){
    if(epoch===state.generation){
      signOut(safeError(error),false);
    }
  }finally{
    $("auth-submit").disabled=false;$("auth-switch").disabled=false;
  }
}
// TWIGGY BROWSER SESSION END

$("auth-form").addEventListener("submit",async event=>{
  event.preventDefault();

$("auth-submit").disabled = true;
$("auth-switch").disabled = true;

setText("auth-error", "");
setText("auth-success", "");

show("auth-error", false);
show("auth-success", false);
  const epoch=state.generation;const email=$("email").value.trim();const password=$("password").value;
  try {
    if(state.authMode==="register"){
      if(!passwordRequirements(password).every(Boolean))throw new UIError("Password must have 8–128 characters, uppercase and lowercase letters, a number and a special character.");
      const reply=await api("/auth/register",{auth:false,method:"POST",body:{full_name:$("full-name").value.trim(),email,password}});
      if(!validRegistrationChallenge(reply))throw new UIError("Verification request could not be confirmed. Please try again.");
      registrationChallenge=reply.challenge_id;
      setMode("verify");setText("auth-success","Verification email submitted to the email server. Check your inbox and spam folder.");show("auth-success",true);
      $("verification-code").focus();return;
    }
    if(state.authMode==="verify"){
      const code=$("verification-code").value.trim();
      if(!registrationChallenge||!validRegistrationCode(code))throw new UIError("Enter the six-digit verification code.");
      const reply=await api("/auth/register/verify",{auth:false,method:"POST",body:{challenge_id:registrationChallenge,code}});
      if(!reply?.user||typeof reply.user.id!=="string"||reply.user.is_active!==true)throw new UIError("Account verification could not be confirmed. Try signing in or contact support.");
      setMode("login");$("full-name").value="";
      setText("auth-success","Email verified. Your account is ready. Sign in with your password.");show("auth-success",true);
      $("password").focus();return;
    }
    if(browserLogoutPromise)await browserLogoutPromise;
    if(epoch!==state.generation)return;
    const token=await api("/ui/session/login",{auth:false,method:"POST",form:{username:email,password}});
    await finishBrowserSignIn(token,epoch);
  }catch(error){if(epoch===state.generation){state.token=null;setText("auth-error",safeError(error));show("auth-error",true);}}
  finally{$("password").value="";$("verification-code").value="";setPasswordVisible(false);updatePasswordFeedback();$("auth-submit").disabled=false;$("auth-switch").disabled=false;}
});
$("logout").addEventListener("click",()=>signOut());
window.addEventListener("pagehide",()=>{state.controller?.abort();stopOrderFeed();stopAllVoice(true);state.token=null;});
window.addEventListener("pageshow",event=>{if(event.persisted){signOut("",false);void restoreBrowserSession();}});
function compactSidebar(){return window.matchMedia("(max-width: 850px)").matches;}
function updateSidebarState(){
  const opened=compactSidebar()?$("sidebar").classList.contains("open"):!$("workspace").classList.contains("sidebar-collapsed");
  $("menu").setAttribute("aria-expanded",String(opened));
  $("menu").setAttribute("aria-label",opened?"Hide navigation":"Show navigation");
}
function resetSidebar(){$("sidebar").classList.remove("open");$("workspace").classList.remove("sidebar-collapsed");updateSidebarState();}
$("menu").addEventListener("click",()=>{
  if(compactSidebar())$("sidebar").classList.toggle("open");
  else $("workspace").classList.toggle("sidebar-collapsed");
  updateSidebarState();
});
function closeMenu(){$("sidebar").classList.remove("open");updateSidebarState();}
window.matchMedia("(max-width: 850px)").addEventListener("change",closeMenu);
updateSidebarState();
$("sidebar-close").addEventListener("click",()=>{closeMenu();$("menu").focus();});
document.addEventListener("keydown",e=>{if(e.key==="Escape"&&$("sidebar").classList.contains("open")){closeMenu();$("menu").focus();}});
function renderConversations() {
  $("conversations").replaceChildren();
  for(const c of state.conversations) {
    if(!validId(c.id)||typeof c.title!=="string")continue;
    const button=node("button","conversation",c.title);button.type="button";
    if(c.id===state.cid)button.setAttribute("aria-current","true");
    button.addEventListener("click",()=>chooseConversation(c.id));
    const row=node("div","conversation-row");
    const rename=node("button","conversation-action","✎");rename.type="button";
    rename.title="Rename conversation";rename.setAttribute("aria-label","Rename "+c.title);
    rename.addEventListener("click",()=>openRename(c.id));
    const remove=node("button","conversation-action conversation-remove","×");remove.type="button";
    remove.title="Delete conversation";remove.setAttribute("aria-label","Delete "+c.title);
    remove.addEventListener("click",()=>deleteConversation(c.id));
    row.append(button,rename,remove);$("conversations").append(row);
  }
  lockControls();
}
async function loadConversations(reset=false) {
  if(reset){state.offset=0;state.conversations=[];}
  const reply=await api(root+"?limit=50&offset="+state.offset);
  if(!Array.isArray(reply.conversations))throw new UIError("Unable to load conversations.");
  const ids=new Set(state.conversations.map(c=>c.id));
  state.conversations.push(...reply.conversations.filter(c=>!ids.has(c.id)));
  state.offset+=reply.conversations.length;
  show("more-conversations",reply.conversations.length===50);
  renderConversations();
}
$("more-conversations").addEventListener("click",async()=>{if(state.loading||state.busy||state.pending)return;state.loading=true;lockControls();try{await loadConversations()}catch(error){if(state.token)notice(safeError(error));}finally{state.loading=false;lockControls();}});
function clearThread() {
  stopAllVoice();
  state.turns.clear();$("messages").replaceChildren();show("welcome",true);
  $("message-input").value="";notice("");show("stream-status",false);
}
function scrollThread(){$("thread").scrollTop=$("thread").scrollHeight;}
function turnFailureMessage(code){
  const descriptions={
    AI_PROVIDER_ERROR:"The Gemini service could not provide a reply. Check model access or API quota.",
    MCP_EXECUTION_ERROR:"The commerce tool service could not verify its response. Check the MCP server connection.",
    AGENT_LIMIT_REACHED:"Genie reached its tool or reasoning limit. Try a smaller request.",
    AGENT_SECURITY_ERROR:"The request was stopped by a verification or safety check.",
    AGENT_REASONING_ERROR:"Genie could not validate the model response.",
    CONVERSATION_CONTEXT_ERROR:"Genie could not load the verified conversation context.",
    INTERNAL_ERROR:"The agent encountered an internal error."
  };
  const detail=Object.hasOwn(descriptions,code)?descriptions[code]:"This turn could not be completed safely.";
  return detail+" Review cart or order status before retrying an action."+(Object.hasOwn(descriptions,code)?" ["+code+"]":"");
}
function turnRecord(turn) {
  if(!turn||!validId(turn.id)||turn.conversation_id!==state.cid||!["RUNNING","COMPLETED","FAILED"].includes(turn.status))throw new UIError("Invalid turn response.");
  let entry=state.turns.get(turn.id);
  if(!entry) {
    const user=node("div","message user");user.append(node("div","message-label","You"));
    const userBody=node("div","message-body");user.append(userBody);
    const assistant=node("div","message assistant");assistant.append(node("div","message-label","✳  Twiggy Genie"));
    const tools=node("div","tool-panel");tools.hidden=true;assistant.append(tools);
    const assistantBody=node("div","message-body");assistant.append(assistantBody);
    const speechButton=node("button","small-button voice-listen","Listen");speechButton.type="button";speechButton.hidden=true;
    speechButton.setAttribute("aria-pressed","false");assistant.append(speechButton);
    $("messages").append(user,assistant);
    entry={userBody,assistantBody,tools,speechButton,events:new Map()};state.turns.set(turn.id,entry);
  }
  show("welcome",false);
  entry.userBody.textContent=typeof turn.user_text==="string"?turn.user_text:"";
  entry.assistantBody.textContent=turn.status==="COMPLETED"?(typeof turn.assistant_text==="string"?turn.assistant_text:"No verified response."):
    turn.status==="FAILED"?turnFailureMessage(turn.failure_code):"Waiting for a verified response…";
  attachReplyVoice(entry,turn);
  scrollThread();
  return entry;
}
function renderEvent(turnId,event) {
  const entry=state.turns.get(turnId);
  if(!entry||event.turn_id!==turnId||!Number.isSafeInteger(event.sequence)||event.sequence<1||typeof event.tool_name!=="string"||
     !["STARTED","SUCCEEDED","FAILED","BLOCKED"].includes(event.event_type))throw new UIError("Invalid tool activity.");
  if(entry.events.has(event.sequence))return;
  const row=node("div","tool-row");
  row.append(node("span","tool-state "+event.event_type.toLowerCase(),event.event_type),
             node("span","tool-name",event.tool_name.replaceAll("_"," ")));
  // Tool arguments, raw results and private model output are not rendered.
  entry.events.set(event.sequence,row);entry.tools.hidden=false;entry.tools.append(row);scrollThread();
}
async function chooseConversation(id) {
  if(state.busy||state.pending||state.loading)return;
  const epoch=state.generation;state.loading=true;lockControls();notice("");
  try {
    const data=await api(pathFor(id)+"/history?limit=100");
    if(!canUse(epoch))return;
    if(!data.conversation||data.conversation.id!==id||!Array.isArray(data.turns))throw new UIError("Invalid history response.");
    endTalkMode("");state.cid=id;showChatView();clearThread();setText("conversation-title",data.conversation.title);show("rename",true);
    for(const turn of data.turns)turnRecord(turn);
    const running=data.turns.find(t=>t.status==="RUNNING");
    if(running){state.pending={cid:id,tid:running.id,cursor:0};notice("This turn is still running. Reconnect to inspect the existing outcome.");}
    renderConversations();closeMenu();
  }catch(error){if(canUse(epoch))notice(safeError(error));}
  finally{if(canUse(epoch)){state.loading=false;lockControls();}}
}
async function createConversation() {
  const response=await api(root,{method:"POST",body:{title:"New conversation"}});
  if(!validId(response.id))throw new UIError("Conversation could not be verified.");
  state.cid=response.id;state.conversations.unshift(response);showChatView();clearThread();
  setText("conversation-title",response.title);show("rename",true);renderConversations();closeMenu();
  return response.id;
}
$("new-chat").addEventListener("click",async()=>{if(state.busy||state.loading||state.pending)return;endTalkMode("");const epoch=state.generation;state.loading=true;lockControls();try{await createConversation();}catch(error){if(canUse(epoch))notice(safeError(error));}finally{if(canUse(epoch)){state.loading=false;lockControls();$("message-input").focus();}}});
let renameTarget=null;
function openRename(id){
  if(state.busy||state.pending||state.loading||!validId(id))return;
  const c=state.conversations.find(item=>item.id===id);if(!c)return;
  renameTarget=id;$("rename-input").value=c.title;$("rename-dialog").showModal();$("rename-input").focus();
}
$("rename").addEventListener("click",()=>openRename(state.cid));
async function deleteConversation(id){
  if(state.busy||state.pending||state.loading||!state.token||!validId(id))return;
  const c=state.conversations.find(item=>item.id===id);if(!c)return;
  if(!window.confirm("Delete this conversation and its messages? Your shopping cart and order history will not be deleted."))return;
  const epoch=state.generation;state.loading=true;lockControls();
  try{
    const result=await api(pathFor(id),{method:"DELETE"});
    if(!canUse(epoch))return;
    if(result?.deleted!==true||result.conversation_id!==id)throw new UIError("Conversation deletion could not be verified.");
    if(state.cid===id){endTalkMode("");state.cid=null;clearThread();showChatView();}
    state.conversations=state.conversations.filter(item=>item.id!==id);renderConversations();
    await loadConversations(true);
    if(canUse(epoch))notice("Conversation deleted. Your orders and cart are unchanged.");
  }catch(error){if(canUse(epoch))notice(safeError(error));}
  finally{if(canUse(epoch)){state.loading=false;lockControls();}}
}
$("rename-cancel").addEventListener("click",()=>$("rename-dialog").close());
$("rename-dialog").addEventListener("close",()=>{renameTarget=null;});
$("rename-form").addEventListener("submit",async e=>{e.preventDefault();if(state.busy||state.pending||state.loading)return;state.loading=true;lockControls();const epoch=state.generation;
  try{const target=renameTarget;if(!validId(target))throw new UIError("Choose a conversation first.");
    const c=await api(pathFor(target),{method:"PATCH",body:{title:$("rename-input").value.trim()}});
    if(!canUse(epoch))return;if(c.id!==target||typeof c.title!=="string")throw new UIError("Rename could not be verified.");
    if(state.cid===target&&currentPanel==="chat")setText("conversation-title",c.title);
    state.conversations=state.conversations.map(item=>item.id===c.id?c:item);renderConversations();$("rename-dialog").close();}
  catch(error){if(canUse(epoch))notice(safeError(error));}
  finally{if(canUse(epoch)){state.loading=false;lockControls();}}
});
for(const button of document.querySelectorAll("[data-prompt]"))button.addEventListener("click",()=>{if(state.busy||state.pending||state.loading)return;$("message-input").value=button.dataset.prompt;$("message-input").focus();});
function streamProgress(label){setText("stream-label",label);show("stream-status",true);}
async function followPending() {
  if(!state.pending||state.busy)return;
  const p=state.pending, epoch=state.generation;state.busy=true;lockControls();notice("");streamProgress("Connecting to Genie…");
  const controller=new AbortController();state.controller=controller;
  let terminal=false, completedTurn=null;
  try{
    const url=p.tid?pathFor(p.cid)+"/turns/"+encodeURIComponent(p.tid)+"/stream?after_sequence="+p.cursor:pathFor(p.cid)+"/messages/stream";
    const headers={Accept:"text/event-stream",Authorization:"Bearer "+state.token};
    const options={method:p.tid?"GET":"POST",headers,signal:controller.signal,cache:"no-store",redirect:"error",credentials:"same-origin"};
    if(!p.tid){headers["Content-Type"]="application/json";options.body=JSON.stringify({user_text:p.text,client_request_id:p.key});}
    const response=await fetch(url,options);
    if(!canUse(epoch))return;
    if(response.status===401){signOut("Your session has expired. Please sign in again.");return;}
    if(!response.ok){
      // Definite request rejection before a new turn is created. Never discard
      // uncertain network or server failures; reconnect with the same request ID.
      if(!p.tid&&[400,403,404,409,422].includes(response.status)){state.pending=null;notice(statusMessage(response.status));}
      throw new UIError(statusMessage(response.status));
    }
    await readSSE(response,({event,id,payload})=>{
      if(!canUse(epoch)||state.pending!==p)throw new UIError("Session changed.");
      if(terminal)throw new UIError("Unexpected data after stream completion.");
      if(event==="turn"){
        const turn=payload.turn;
        if(!turn||!validId(turn.id)||turn.conversation_id!==p.cid||(p.tid&&turn.id!==p.tid))throw new UIError("Invalid stream turn.");
        p.tid=turn.id;turnRecord(turn);
      }else if(event==="model_progress"){
        if(!p.tid||!Number.isSafeInteger(payload.provider_frames_received)||payload.provider_frames_received<0||
          !["start","receiving","complete"].includes(payload.state))throw new UIError("Invalid provider progress.");
        streamProgress(payload.state==="complete"?"Checking model response…":payload.state==="start"?"Genie is thinking…":"Receiving verified stream progress…");
      }else if(event==="tool_event"){
        if(!p.tid||String(payload.sequence)!==id||!Number.isSafeInteger(payload.sequence)||payload.sequence<=p.cursor)throw new UIError("Invalid tool sequence.");
        renderEvent(p.tid,payload);p.cursor=payload.sequence;
        if(payload.event_type==="SUCCEEDED"&&["add_to_cart","update_cart_quantity","remove_from_cart","replace_cart_item","clear_cart","place_order"].includes(payload.tool_name))void refreshLiveCart(true);
        streamProgress(payload.event_type==="STARTED"?"Using "+payload.tool_name.replaceAll("_"," ")+"…":"Checking tool results…");
      }else if(event==="final"){
        const turn=payload.turn;
        if(!p.tid||!turn||turn.id!==p.tid||!["COMPLETED","FAILED"].includes(turn.status))throw new UIError("Invalid final response.");
        turnRecord(turn);terminal=true;state.pending=null;completedTurn=turn;
      }else if(event==="paused"||event==="error"){
        if(p.tid&&payload.turn_id!==p.tid)throw new UIError("Invalid recovery reference.");
        throw new UIError("Outcome not yet confirmed. Reconnect to the existing turn; do not repeat the action.");
      }else throw new UIError("Unknown stream event.");
    });
    if(!terminal)throw new UIError("The stream ended without a final response. Reconnect to inspect the existing turn.");
  }catch(error){if(canUse(epoch))notice(state.pending?"Connection or outcome interrupted. Reconnect to the existing turn.":safeError(error));}
  finally{if(canUse(epoch)){state.busy=false;state.controller=null;show("stream-status",false);lockControls();if(!state.pending)$("message-input").focus();void refreshLiveCart(true);
    if(completedTurn&&terminal)autoSpeakCompletedTurn(completedTurn);
    else if(voiceState.talk)endTalkMode("Connection interrupted. Reconnect before restarting Talk mode.");
  }}
}
$("reconnect").addEventListener("click",followPending);
$("composer").addEventListener("submit",async e=>{
  e.preventDefault();if(state.busy||state.loading||state.pending||!state.token)return;
  const text=$("message-input").value.trim();if(!text)return;
  if(voiceCommand(text)){ $("message-input").value="";handleVoiceCommand(text);return; }
  const epoch=state.generation;state.loading=true;lockControls();
  try{
    if(!state.cid)await createConversation();
    if(!canUse(epoch))return;
    const key=crypto.randomUUID();
    state.pending={cid:state.cid,tid:null,key,text,cursor:0};$("message-input").value="";
    state.loading=false;await followPending();
  }catch(error){if(canUse(epoch)){notice(safeError(error));$("message-input").value=text;}}
  finally{if(canUse(epoch)){state.loading=false;lockControls();}}
});
$("message-input").addEventListener("keydown",e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();$("composer").requestSubmit();}});
setMode("login");

// TWIGGY LIVE CART START
const liveCart={data:null,serial:0,controller:null,writing:false,error:"",loading:false};
function cartInteger(v,min=0,max=Number.MAX_SAFE_INTEGER){return Number.isSafeInteger(v)&&v>=min&&v<=max;}
function cartMoney(v){return v===null||cartInteger(v);}
function validateLiveCart(value,customerId){
  if(!value||typeof value!=="object"||Array.isArray(value)||!customerId||value.user_id!==customerId||
    !cartInteger(value.revision)||!Array.isArray(value.items)||!Array.isArray(value.issues)||
    !cartInteger(value.total_items)||!cartInteger(value.total_quantity)||!cartMoney(value.subtotal)||
    value.currency!=="INR"||typeof value.pricing_scope!=="string"||
    typeof value.is_empty!=="boolean"||typeof value.is_valid!=="boolean"||
    typeof value.requires_additional_confirmation!=="boolean"||
    !(value.preferred_budget===null||(typeof value.preferred_budget==="number"&&Number.isFinite(value.preferred_budget)&&value.preferred_budget>0)))
    throw new UIError("Cart response could not be verified.");
  const ids=new Set();
  for(const i of value.items){
    if(!i||typeof i.dish_id!=="string"||!i.dish_id.trim()||i.dish_id.length>128||ids.has(i.dish_id)||
       !cartInteger(i.quantity,1,99)||!cartMoney(i.unit_price)||!cartMoney(i.line_total)||
       typeof i.is_valid!=="boolean"||!Array.isArray(i.issues)||i.issues.some(x=>typeof x!=="string"))
      throw new UIError("Cart item could not be verified.");
    ids.add(i.dish_id);
  }
  if(value.total_items!==value.items.length||value.total_quantity!==value.items.reduce((n,i)=>n+i.quantity,0)||
     value.is_empty!==(value.items.length===0)||value.issues.some(i=>!i||typeof i.message!=="string"))
    throw new UIError("Cart totals could not be verified.");
  return value;
}
function liveCartVisible(){return !!state.token&&(currentPanel==="chat"||currentPanel==="cart");}
function liveCartLocked(){return !state.token||state.busy||state.loading||!!state.pending||liveCart.writing;}
function resetLiveCart(){
  liveCart.serial++;liveCart.controller?.abort();liveCart.controller=null;
  liveCart.data=null;liveCart.writing=false;liveCart.loading=false;liveCart.error="";
  $("live-cart-content").replaceChildren();$("live-cart").classList.remove("live-cart-open");
  $("live-cart-toggle").setAttribute("aria-expanded","false");setText("live-cart-count","");
}
function liveCartControls(){
  for(const button of document.querySelectorAll("[data-live-cart-action]")){
    button.disabled=liveCartLocked()||button.dataset.unavailable==="true"||(!liveCart.data&&button.dataset.liveCartAction==="mutation");
  }
}
function cartAction(label,callback,unavailable=false,kind="mutation",primary=false){
  const b=node("button",primary?"primary live-cart-review":"small-button live-cart-action",label);
  b.type="button";b.dataset.liveCartAction=kind;b.dataset.unavailable=String(unavailable);
  b.addEventListener("click",()=>{if(!b.disabled&&!liveCartLocked()&&liveCartVisible())callback();});
  return b;
}
function renderLiveCart(){
  if(!liveCartVisible())return;
  const panel=currentPanel==="chat"?$("live-cart-content"):$("commerce-panel");
  panel.replaceChildren();
  if(currentPanel==="cart")panel.append(heading("Your cart","Review the server-validated cart before ordering."));
  const header=node("div","live-cart-header");
  header.append(node("strong","","Your cart"),cartAction("Refresh",()=>refreshLiveCart(),false,"read"));
  panel.append(header);
  if(liveCart.error){const error=node("p","live-cart-warning",liveCart.error);error.setAttribute("role","status");panel.append(error);}
  const data=liveCart.data;
  if(!data){
    panel.append(node("p","card-detail",liveCart.loading?"Loading your cart…":"Cart unavailable. Refresh to check the current state."));
    setText("live-cart-count","");liveCartControls();return;
  }
  setText("live-cart-count",String(data.total_quantity));
  panel.append(node("p","card-detail",data.total_quantity+" item(s) · Server-validated snapshot"));
  if(data.is_empty)panel.append(node("p","live-cart-empty","Your cart is empty. Ask Genie to find food you like."));
  const items=node("div","live-cart-items");
  for(const item of data.items){
    const row=node("article","live-cart-item");
    const photo=dishPhoto(item);
    const detail=node("div","live-cart-detail");
    detail.append(node("h3","",displayValue(item.dish_name)),node("p","card-detail",displayValue(item.restaurant)),
      node("strong","live-cart-price",rupees(item.line_total)),node("p","card-detail","Unit price: "+rupees(item.unit_price)));
    const controls=node("div","live-cart-quantity");
    const minus=cartAction("−",()=>mutateLiveCart(item,item.quantity-1),item.quantity<=1);
    minus.setAttribute("aria-label","Decrease quantity of "+displayValue(item.dish_name));
    const plus=cartAction("+",()=>mutateLiveCart(item,item.quantity+1),item.quantity>=99);
    plus.setAttribute("aria-label","Increase quantity of "+displayValue(item.dish_name));
    const remove=cartAction("Remove",()=>mutateLiveCart(item,null));
    remove.setAttribute("aria-label","Remove "+displayValue(item.dish_name));
    controls.append(minus,node("span","",String(item.quantity)),plus,remove);
    detail.append(controls);
    if(!item.is_valid)detail.append(node("p","live-cart-warning","Needs review"));
    for(const issue of item.issues)detail.append(node("p","live-cart-warning",issue));
    row.append(photo,detail);items.append(row);
  }
  panel.append(items);
  const totals=node("section","live-cart-totals");
  totals.append(infoRows([["Subtotal",rupees(data.subtotal)],["Saved budget",data.preferred_budget===null?"Not set":rupees(data.preferred_budget)],["Cart safety",data.is_valid?"Server checks passed":"Review required"]]));
  if(data.subtotal!==null&&data.preferred_budget!==null&&data.subtotal>data.preferred_budget)
    totals.append(node("p","live-cart-warning","Subtotal exceeds saved budget."));
  if(data.requires_additional_confirmation)
    totals.append(node("p","live-cart-warning","Additional confirmation required for this order."));
  for(const issue of data.issues)totals.append(node("p","live-cart-warning",issue.message));
  totals.append(node("p","card-detail","Listed-food subtotal only. Verify allergens with the restaurant; orders are simulated."));
  totals.append(cartAction("Review order with Genie →",()=>{
    draftPrompt("Review my current cart and prepare an order preview if it is safe and ready. Do not place an order. Wait for my explicit confirmation.");
  },data.is_empty||!data.is_valid,"review",true));
  if(typeof ui20CheckoutControl==="function")totals.append(ui20CheckoutControl(data));
  panel.append(totals);liveCartControls();
}
async function refreshLiveCart(force=false){
  if(!liveCartVisible()||liveCart.writing)return;
  if(liveCart.loading&&!force)return;
  const epoch=state.generation,serial=++liveCart.serial;
  liveCart.controller?.abort();const controller=new AbortController();liveCart.controller=controller;
  liveCart.loading=true;
  if(!liveCart.data)renderLiveCart();
  try{
    const next=validateLiveCart(await api("/cart",{signal:controller.signal}),state.customerId);
    if(!canUse(epoch)||serial!==liveCart.serial||!liveCartVisible())return;
    if(!liveCart.data||JSON.stringify(next)!==JSON.stringify(liveCart.data)||liveCart.error){
      liveCart.data=next;liveCart.error="";renderLiveCart();
    }
  }catch(error){
    if(canUse(epoch)&&serial===liveCart.serial&&liveCartVisible()){
      liveCart.loading=false;liveCart.data=null;liveCart.error="Could not verify the current cart. Refresh before changing anything.";renderLiveCart();
    }
  }finally{
    if(serial===liveCart.serial){liveCart.loading=false;liveCart.controller=null;liveCartControls();}
  }
}
function liveCartRequest(item,quantity,revision){
  if(!item||typeof item.dish_id!=="string"||!item.dish_id.trim()||item.dish_id.length>128||
     !cartInteger(revision)||(quantity!==null&&!cartInteger(quantity,1,99)))
    throw new UIError("Invalid cart change.");
  const path="/cart/items/"+encodeURIComponent(item.dish_id)+"?expected_revision="+revision;
  return quantity===null?{path,options:{method:"DELETE"}}:{path,options:{method:"PATCH",body:{quantity}}};
}
async function mutateLiveCart(item,quantity){
  if(liveCartLocked()||!liveCartVisible()||!liveCart.data)return;
  const epoch=state.generation,cart=liveCart.data;
  const actual=cart.items.find(i=>i.dish_id===item.dish_id);
  if(!actual||actual.quantity!==item.quantity)return;
  const req=liveCartRequest(actual,quantity,cart.revision);
  liveCart.serial++;liveCart.controller?.abort();liveCart.controller=null;liveCart.loading=false;
  liveCart.writing=true;state.loading=true;lockControls();
  let error="";
  try{
    const result=validateLiveCart(await api(req.path,req.options),state.customerId);
    if(!canUse(epoch))return;
    liveCart.data=result;liveCart.error="";renderLiveCart();
  }catch(e){
    if(canUse(epoch)){
      liveCart.data=null;error="Change not confirmed. Cart may have changed or a safety rule blocked it. Check the refreshed cart before retrying.";
      liveCart.error=error;renderLiveCart();
    }
  }finally{
    if(canUse(epoch)){
      liveCart.writing=false;state.loading=false;lockControls();
      await refreshLiveCart(true);
      if(canUse(epoch)&&error){liveCart.error=error;renderLiveCart();}
    }
  }
}
function liveCartNavigation(section){
  const chat=section==="chat"&&!!state.token;
  $("workspace").classList.toggle("has-live-cart",chat);show("live-cart",chat);show("live-cart-toggle",chat);
  if(!chat){$("live-cart").classList.remove("live-cart-open");$("live-cart-toggle").setAttribute("aria-expanded","false");}
  if(section!=="chat"&&section!=="cart"){
    liveCart.serial++;liveCart.controller?.abort();liveCart.controller=null;liveCart.loading=false;
    liveCart.data=null;liveCart.error="";$("live-cart-content").replaceChildren();setText("live-cart-count","");
  }
}
async function openLiveCartPage(){
  selectNavigation("cart");closeMenu();notice("");
  show("thread",false);show("compose",false);show("rename",false);show("commerce-panel",true);
  setText("conversation-title","Your cart");setText("topbar-subtitle","Manage your cart");
  $("commerce-panel").scrollTop=0;renderLiveCart();await refreshLiveCart(true);
}
function toggleLiveCart(open){
  $("live-cart").classList.toggle("live-cart-open",open);
  $("live-cart-toggle").setAttribute("aria-expanded",String(open));
  if(open){$("live-cart-close").focus();void refreshLiveCart();}
  else $("live-cart-toggle").focus();
}
$("live-cart-toggle").addEventListener("click",()=>toggleLiveCart(!$("live-cart").classList.contains("live-cart-open")));
$("live-cart-close").addEventListener("click",()=>toggleLiveCart(false));
document.addEventListener("keydown",event=>{
  if(event.key==="Escape"&&$("live-cart").classList.contains("live-cart-open"))toggleLiveCart(false);
});
window.addEventListener("focus",()=>{if(liveCartVisible())void refreshLiveCart();});
document.addEventListener("visibilitychange",()=>{if(!document.hidden&&liveCartVisible())void refreshLiveCart();});
window.setInterval(()=>{if(!document.hidden&&liveCartVisible())void refreshLiveCart();},8000);
// TWIGGY LIVE CART END

// TWIGGY COMPLETE STEP 20 START
function ui20Id(value){return typeof value==="string"&&value.trim()===value&&value.length>0&&value.length<=128;}
function ui20Owner(value){if(!value||value.user_id!==state.customerId)throw new UIError("Account data could not be verified.");return value;}
function ui20Idle(){return !!state.token&&!state.loading&&!state.busy&&!state.pending&&!liveCart.writing;}
function ui20AddRequest(dishId,revision){
  if(!ui20Id(dishId)||!cartInteger(revision))throw new UIError("Invalid dish or cart reference.");
  return {path:"/cart/items?expected_revision="+revision,options:{method:"POST",body:{dish_id:dishId,quantity:1}}};
}
function ui20AddControl(dish){
  const wrap=node("div","ui20-add");
  const id=dish.dish_id??dish.id;
  const status=node("p","card-detail","");
  status.setAttribute("role","status");
  const add=node("button","primary","Add to cart +");add.type="button";
  add.disabled=!ui20Id(id);
  if(!ui20Id(id))status.textContent="Dish ID unavailable.";
  add.addEventListener("click",async()=>{
    if(!ui20Idle()||add.disabled)return;
    const epoch=state.generation,section=currentPanel;
    state.loading=true;lockControls();add.disabled=true;status.textContent="Checking cart and saved preferences…";
    let uncertain=false;
    try{
      const current=validateLiveCart(await api("/cart"),state.customerId);
      if(!canUse(epoch)||currentPanel!==section)return;
      const req=ui20AddRequest(id,current.revision);
      uncertain=true;
      const result=validateLiveCart(await api(req.path,req.options),state.customerId);
      if(!canUse(epoch)||currentPanel!==section)return;
      uncertain=false;
      status.textContent="Added successfully · "+result.total_quantity+" item(s) in cart · "+rupees(result.subtotal);
    }catch(error){
      if(canUse(epoch)&&currentPanel===section)status.textContent=uncertain?"Add not confirmed. Open your cart to check the outcome before trying again. Safety, availability or a cart revision conflict may have blocked it.":"Could not verify your cart. Check your account, preferences and connection.";
    }finally{
      if(canUse(epoch)){state.loading=false;lockControls();add.disabled=uncertain||!ui20Id(id);}
    }
  });
  wrap.append(add,status,panelButton("View cart →",()=>openPanel("cart")));
  return wrap;
}
function ui20Field(form,label,name,type,value,attrs={}){
  const input=discoveryInput(type,String(value??""),"");
  for(const [k,v] of Object.entries(attrs))input[k]=v;
  input.name=name;
  form.append(discoveryField(label,input));return input;
}
function ui20SelectField(form,label,name,choices,value){
  const sel=discoverySelect(choices,value);sel.name=name;
  form.append(discoveryField(label,sel));return sel;
}
function ui20Status(form){const s=node("p","ui20-form-status","");s.setAttribute("role","status");form.append(s);return s;}
function ui20Submit(form,label){const b=node("button","primary",label);b.type="submit";form.append(b);return b;}
function ui20Changed(old,next){return Object.fromEntries(Object.entries(next).filter(([key,value])=>JSON.stringify(old[key])!==JSON.stringify(value)));}
function ui20Number(value,lower,upper,nullable=false){
  if(nullable&&String(value).trim()==="")return null;
  if(String(value).trim()==="")throw new UIError("A required number is missing.");
  const n=Number(value);
  if(!Number.isFinite(n)||n<lower||n>upper)throw new UIError("Check the supplied number.");
  return n;
}
async function ui20Mutation(status,operation,success,form=null){
  if(!ui20Idle())return;
  const epoch=state.generation,section=currentPanel;
  const disabled=form?Array.from(form.querySelectorAll("input,select,textarea,button")).map(x=>[x,x.disabled]):[];
  state.loading=true;lockControls();for(const [x] of disabled)x.disabled=true;
  status.textContent="Saving…";
  let result,ok=false;
  try{result=await operation();if(canUse(epoch)&&currentPanel===section){ok=true;status.textContent="Saved."}}
  catch(e){if(canUse(epoch)&&currentPanel===section)status.textContent="Operation not confirmed. "+safeError(e)+" Refresh before repeating an uncertain operation.";}
  finally{if(canUse(epoch)){state.loading=false;lockControls();for(const [x,old] of disabled)x.disabled=old;}}
  if(ok&&canUse(epoch)&&currentPanel===section)await success(result);
}
function ui20ProfilePayload(fields){
  const list=value=>String(value).split(",").map(x=>x.trim()).filter(Boolean);
  return {preferred_city:fields.city.value.trim(),diet:fields.diet.value,
    allergens:list(fields.allergens.value),disliked_ingredients:list(fields.dislikes.value),jain_only:fields.jain.checked,
    max_spice:ui20Number(fields.spice.value,0,5),preferred_budget:ui20Number(fields.budget.value,0.01,Number.MAX_SAFE_INTEGER,true),
    min_rating:ui20Number(fields.rating.value,0,5),preferred_platform:fields.platform.value.trim()};
}
function ui20ProfileForm(panel,profile){
  ui20Owner(profile);
  panel.append(heading("Your preferences","Update the preferences used by Genie and cart safety checks."));
  const form=node("form","ui20-form");
  const f={};
  f.city=ui20Field(form,"Preferred city","preferred_city","text",profile.preferred_city,{maxLength:100});
  f.diet=ui20SelectField(form,"Diet","diet",Object.entries(dietLabels),profile.diet);
  f.allergens=ui20Field(form,"Allergens (comma separated)","allergens","text",profile.allergens.join(", "));
  f.dislikes=ui20Field(form,"Disliked ingredients (comma separated)","disliked_ingredients","text",profile.disliked_ingredients.join(", "));
  f.jain=node("input","");f.jain.type="checkbox";f.jain.checked=profile.jain_only===true;
  form.append(discoveryField("Require Jain food",f.jain));
  f.spice=ui20Field(form,"Maximum spice (0–5)","max_spice","number",profile.max_spice,{min:0,max:5,step:1,required:true});
  f.budget=ui20Field(form,"Meal budget (₹, blank means no limit)","preferred_budget","number",profile.preferred_budget,{min:0.01,step:"0.01"});
  f.rating=ui20Field(form,"Minimum rating (0–5)","min_rating","number",profile.min_rating,{min:0,max:5,step:"0.1",required:true});
  f.platform=ui20Field(form,"Preferred ordering platform","preferred_platform","text",profile.preferred_platform,{maxLength:100});
  ui20Submit(form,"Save preferences");const status=ui20Status(form);
  form.addEventListener("submit",async e=>{
    e.preventDefault();if(!ui20Idle())return;
    let payload;
    try{payload=ui20Changed(profile,ui20ProfilePayload(f));if(!Object.keys(payload).length){status.textContent="No changes to save.";return;}}
    catch(error){status.textContent=safeError(error);return;}
    await ui20Mutation(status,async()=>ui20Owner(await api("/profile",{method:"PATCH",body:payload})),()=>ui20Open("profile","Preferences saved."),form);
  });
  panel.append(form);
  panel.append(panelButton("Reset saved preferences",async()=>{
    if(!window.confirm("Reset all saved food preferences to defaults?"))return;
    await ui20Mutation(status,async()=>ui20Owner(await api("/profile/reset",{method:"POST",body:{confirm:true}})),()=>ui20Open("profile","Preferences reset."));
  }));
}
const ui20AddressFields=[
  ["Label","label",true],["Recipient name","recipient_name",true],["Phone","phone",true],
  ["Address line 1","address_line1",true],["Address line 2","address_line2",false],
  ["Landmark","landmark",false],["City","city",true],["State","state",true],["Postal code","postal_code",true]
];
function ui20AddressPayload(fields){
  const out={};
  for(const [,name,required] of ui20AddressFields){out[name]=fields[name].value.trim();if(required&&!out[name])throw new UIError("Complete the required address fields.");}
  out.latitude=ui20Number(fields.latitude.value,-90,90);out.longitude=ui20Number(fields.longitude.value,-180,180);
  return out;
}
function ui20AddressEditor(container,address=null){
  const edit=address!==null;
  if(edit&&(!ui20Id(address.id)||address.user_id!==undefined&&address.user_id!==state.customerId))throw new UIError("Address identity could not be verified.");
  const form=node("form","ui20-form");
  form.append(node("h3","",edit?"Edit delivery address":"New delivery address"));
  const fields={};
  for(const [label,name,required] of ui20AddressFields)
    fields[name]=ui20Field(form,label,name,name==="phone"?"tel":"text",address?.[name],{required});
  fields.latitude=ui20Field(form,"Latitude (from your actual delivery location)","latitude","number",address?.latitude,{min:-90,max:90,step:"any",required:true});
  fields.longitude=ui20Field(form,"Longitude (from your actual delivery location)","longitude","number",address?.longitude,{min:-180,max:180,step:"any",required:true});
  form.append(node("p","card-detail","Use accurate map coordinates for delivery estimates. Do not enter invented coordinates."));
  ui20Submit(form,edit?"Save changes":"Save new address");const status=ui20Status(form);
  form.append(panelButton("Cancel",()=>container.replaceChildren()));
  form.addEventListener("submit",async event=>{
    event.preventDefault();if(!ui20Idle())return;let payload;
    try{payload=ui20AddressPayload(fields);if(edit)payload=ui20Changed(address,payload);}
    catch(error){status.textContent=safeError(error);return;}
    if(!Object.keys(payload).length){status.textContent="No changes to save.";return;}
    const path="/profile/addresses"+(edit?"/"+encodeURIComponent(address.id):"");
    await ui20Mutation(status,()=>api(path,{method:edit?"PATCH":"POST",body:payload}),()=>ui20Open("addresses","Address saved."),form);
  });
  container.replaceChildren(form);form.scrollIntoView({block:"nearest"});
}
function ui20Addresses(panel,addresses){
  panel.append(heading("Delivery addresses","Manage the destination used by Genie and delivery estimates."));
  const editor=node("div","ui20-editor"),status=node("p","ui20-form-status","");
  status.setAttribute("role","status");
  panel.append(panelButton("+ Add new address",()=>ui20AddressEditor(editor),true),editor,status);
  if(!addresses.length)panel.append(card("Address book","No saved addresses"));
  for(const a of addresses){
    if(!ui20Id(a.id)||a.user_id!==undefined&&a.user_id!==state.customerId)throw new UIError("Address identity could not be verified.");
    const el=listCard(displayValue(a.label),a.is_default?"Default address":"Saved address",
      [["Recipient",displayValue(a.recipient_name)],["Phone",displayValue(a.phone)],["Address",displayValue([a.address_line1,a.address_line2,a.landmark].filter(Boolean).join(", "))],["City",displayValue(a.city)],["State",displayValue(a.state)],["Postal code",displayValue(a.postal_code)]]);
    const buttons=node("div","ui20-actions");
    buttons.append(panelButton("Edit",()=>ui20AddressEditor(editor,a)));
    if(!a.is_default)buttons.append(panelButton("Set default",()=>ui20Mutation(status,()=>api("/profile/addresses/"+encodeURIComponent(a.id)+"/default",{method:"PATCH"}),()=>ui20Open("addresses","Default address updated."))));
    buttons.append(panelButton("Delete",async()=>{
      if(window.confirm("Delete the saved "+displayValue(a.label)+" address?"))
        await ui20Mutation(status,()=>api("/profile/addresses/"+encodeURIComponent(a.id),{method:"DELETE"}),()=>ui20Open("addresses","Address deleted."));
    }));
    el.append(buttons);panel.append(el);
  }
}
const ui20Statuses=["PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED","CANCELLED"];
let ui20Tracking=null;
function ui20StopTracking(){if(ui20Tracking){clearInterval(ui20Tracking.timer);ui20Tracking=null;}}
function ui20OrderDetails(panel,o){
  ui20Owner(o);
  if(!ui20Id(o.order_id)||!ui20Statuses.includes(o.status)||o.order_mode!=="simulation")throw new UIError("Order response could not be verified.");
  const el=listCard("Order "+o.order_id,o.status,[["Total",rupees(o.total_price)],["Quantity",countValue(o.total_quantity)],["ETA",displayValue(o.eta_minutes)+" min (approximate)"],["Mode","Simulation"]]);
  if(Array.isArray(o.items)){
    const itemList=node("div","ui20-order-lines");
    for(const i of o.items)itemList.append(node("p","",displayValue(i.dish_name)+" × "+countValue(i.quantity)+" — "+rupees(i.line_total)));
    el.append(itemList);
  }
  if(Array.isArray(o.status_history)){
    const timeline=node("ol","ui20-timeline");
    for(const event of o.status_history)timeline.append(node("li","",displayValue(event.status)+" · "+displayValue(event.created_at??event.changed_at??event.timestamp)));
    el.append(timeline);
  }
  panel.append(el);
  if(o.can_cancel===true)panel.append(panelButton("Cancel simulated order",async()=>{
    if(!window.confirm("Cancel this simulated order?"))return;
    ui20StopTracking();const status=node("p","ui20-form-status","");panel.append(status);
    await ui20Mutation(status,async()=>ui20Owner(await api("/orders/"+encodeURIComponent(o.order_id)+"/cancel",{method:"POST"})),()=>ui20Track(o.order_id));
  }));
}
async function ui20Track(id){
  if(!ui20Idle()||!ui20Id(id)||currentPanel!=="orders")return;
  ui20StopTracking();const epoch=state.generation;const panel=$("commerce-panel");
  const detail=node("div","ui20-track");const status=node("p","card-detail","Loading order status…");
  panel.replaceChildren(panelButton("← Order history",()=>ui20Open("orders")),heading("Track simulated order","Status is refreshed automatically while this page is open."),status,detail);
  let running=false;
  const tracker={timer:null,id};ui20Tracking=tracker;
  const refresh=async()=>{
    if(running||!canUse(epoch)||currentPanel!=="orders"||ui20Tracking!==tracker||state.loading||state.busy||state.pending)return;
    running=true;
    try{
      const data=ui20Owner(await api("/orders/"+encodeURIComponent(id)));
      if(!canUse(epoch)||currentPanel!=="orders"||ui20Tracking!==tracker)return;
      if(data.order_id!==id)throw new UIError("Order identity changed.");
      detail.replaceChildren();ui20OrderDetails(detail,data);status.textContent="Latest server status · "+new Date().toLocaleTimeString();
      if(data.is_terminal===true)ui20StopTracking();
    }catch(e){if(canUse(epoch)&&ui20Tracking===tracker){status.textContent="Order status unavailable. Return to history to retry.";ui20StopTracking();}}
    finally{running=false;}
  };
  tracker.timer=setInterval(refresh,5000);await refresh();
}
function ui20Orders(panel,data,offset=0){
  const orders=listResponse(data,"orders");
  panel.append(heading("Order history","Orders are simulated. No payment or real delivery is made."),card("Total orders",countValue(data.total_orders)));
  if(!orders.length)panel.append(card("History","No orders yet"));
  for(const o of orders){
    if(!ui20Id(o.order_id))throw new UIError("Order reference invalid.");
    const el=listCard("Order "+o.order_id,displayValue(o.status),[["Total",rupees(o.total_price)],["Items",countValue(o.total_quantity)],["Mode",displayValue(o.order_mode)],["Updated",displayValue(o.updated_at)]]);
    el.append(panelButton("Track order →",()=>ui20Track(o.order_id)));panel.append(el);
  }
  const navigation=node("div","ui20-actions");
  if(offset>0)navigation.append(panelButton("Previous page",()=>ui20Open("orders","",Math.max(0,offset-20))));
  if(offset+orders.length<data.total_orders)navigation.append(panelButton("Next page",()=>ui20Open("orders","",offset+20)));
  panel.append(navigation);
}
async function ui20Open(section,message="",offset=0){
  if(!ui20Idle()||!["profile","addresses","orders"].includes(section))return;
  ui20StopTracking();const epoch=state.generation;
  state.loading=true;lockControls();selectNavigation(section);closeMenu();notice(message);
  show("thread",false);show("compose",false);show("rename",false);show("commerce-panel",true);
  setText("conversation-title",panelTitles[section]);setText("topbar-subtitle","Manage your food experience");
  const panel=$("commerce-panel");panel.replaceChildren(node("p","panel-loading","Loading…"));panel.scrollTop=0;
  try{
    const path=section==="profile"?"/profile":section==="addresses"?"/profile/addresses":"/orders?limit=20&offset="+offset;
    const data=await api(path);
    if(!canUse(epoch)||currentPanel!==section)return;
    panel.replaceChildren(panelButton("Refresh",()=>ui20Open(section,"",offset)));
    if(section==="profile")ui20ProfileForm(panel,data);
    else if(section==="addresses")ui20Addresses(panel,addressRows(data));
    else ui20Orders(panel,data,offset);
  }catch(e){if(canUse(epoch)&&currentPanel===section)panel.replaceChildren(errorCard(panelTitles[section]),panelButton("Retry",()=>ui20Open(section,"",offset)));}
  finally{if(canUse(epoch)){state.loading=false;lockControls();}}
}
let ui20Checkout=null;
function ui20CloseCheckout(){
  if(ui20Checkout){const d=ui20Checkout;ui20Checkout=null;if(d.open)d.close();d.remove();}
}
function ui20PreviewValid(data,stage){
  if(!data||data.order_mode!=="simulation"||data.currency!=="INR"||data.pricing_scope!=="dish_subtotal"||
    data.order_placed!==false||!ui20Id(data.confirmation_id)||!Number.isFinite(data.expires_at)||
    !cartInteger(data.total_price)||!Array.isArray(data.items)||!data.items.length||!cartInteger(data.eta_minutes)||
    data.status!==(stage==="initial"?"AWAITING_CONFIRMATION":"AWAITING_ADDITIONAL_CONFIRMATION")||
    data.confirmation_stage!==(stage==="initial"?"initial":"high_value_confirmation")||typeof data.requires_additional_confirmation!=="boolean")
    throw new UIError("Order preview could not be verified.");
  if(stage==="initial"&&(!data.delivery_address||data.user_id!==state.customerId))throw new UIError("Order delivery or account could not be verified.");
  let total=0;
  for(const i of data.items){
    if(!ui20Id(i.dish_id)||!cartInteger(i.quantity,1,99)||!cartInteger(i.line_total)||typeof i.dish_name!=="string")throw new UIError("Invalid preview item.");
    total+=i.line_total;
  }
  if(!Number.isSafeInteger(total)||total!==data.total_price||data.requires_additional_confirmation!==(total>2000))throw new UIError("Order preview totals could not be verified.");
  return data;
}
function ui20CheckoutAddressHelp(context,customerId){
  if(!customerId||!context||context.user_id!==customerId||
    typeof context.has_default_address!=="boolean"||typeof context.eta_available!=="boolean"||
    (context.eta_available&&!context.has_default_address))
    throw new UIError("Delivery readiness could not be verified.");
  if(!context.has_default_address)return "Add a default delivery address before checking out. Your cart has been kept unchanged.";
  if(!context.eta_available)return "Your default delivery address is incomplete or unsupported. Update the city and accurate location before checking out. Your cart has been kept unchanged.";
  return null;
}
async function ui20StartCheckout(){
  if(!ui20Idle()||!liveCart.data||liveCart.data.is_empty||!liveCart.data.is_valid)return;
  const epoch=state.generation;state.loading=true;lockControls();
  let addressHelp=null;
  try{
    const context=await api("/profile/context");
    if(!canUse(epoch))return;
    addressHelp=ui20CheckoutAddressHelp(context,state.customerId);
    if(!addressHelp){
      const preview=ui20PreviewValid(await api("/orders/preview",{method:"POST"}),"initial");
      if(!canUse(epoch))return;
      ui20CheckoutDialog(preview,preview.delivery_address,"initial");
    }
  }catch(e){if(canUse(epoch))notice("Unable to prepare a verified order preview. Check your delivery address, cart and saved preferences. "+safeError(e));}
  finally{if(canUse(epoch)){state.loading=false;lockControls();}}
  if(addressHelp&&canUse(epoch))await ui20Open("addresses",addressHelp);
}
function ui20CheckoutDialog(preview,address,stage){
  ui20CloseCheckout();
  const dialog=node("dialog","ui20-checkout");
  const headingText=stage==="initial"?"Review your simulated order":"Confirm high-value order";
  dialog.setAttribute("aria-label",headingText);
  dialog.append(node("h2","",headingText),node("p","card-detail","No real purchase, payment or delivery will occur."));
  for(const i of preview.items)dialog.append(node("p","",i.dish_name+" × "+i.quantity+" — "+rupees(i.line_total)));
  dialog.append(infoRows([["Dish subtotal",rupees(preview.total_price)],["Approximate ETA",preview.eta_minutes+" min"],["Delivery address",displayValue([address.address_line1,address.address_line2,address.city,address.postal_code].filter(Boolean).join(", "))],["Mode","Simulation"]]),
    node("p","card-detail","Allergy checks use recorded catalog data; cross-contamination cannot be guaranteed."));
  if(preview.requires_additional_confirmation)dialog.append(node("p","live-cart-warning",stage==="initial"?"Above ₹2,000: a second explicit approval will be required.":"This is the second confirmation. Confirm only if the displayed order is correct."));
  const status=node("p","ui20-form-status","");status.setAttribute("role","status");
  const actions=node("div","ui20-actions"),cancel=node("button","small-button","Cancel preview"),confirm=node("button","primary",stage==="initial"?"Confirm simulated order":"Confirm again — place simulated order");
  cancel.type=confirm.type="button";
  cancel.addEventListener("click",()=>{if(!state.loading)ui20CloseCheckout();});
  dialog.addEventListener("cancel",e=>{e.preventDefault();if(!state.loading)ui20CloseCheckout();});
  const epoch=state.generation;let consumed=false;
  confirm.addEventListener("click",async()=>{
    if(consumed||!ui20Idle()||ui20Checkout!==dialog)return;
    if(Date.now()/1000>=preview.expires_at){status.textContent="Preview expired. Close it and request a new preview.";confirm.disabled=true;return;}
    consumed=true;confirm.disabled=cancel.disabled=true;state.loading=true;lockControls();status.textContent="Verifying confirmation…";
    let second=null,placed=null;
    try{
      const data=await api("/orders/place",{method:"POST",body:{confirmation_id:preview.confirmation_id,confirm:true}});
      if(!canUse(epoch))return;
      if(data?.order_placed===false&&data.status==="AWAITING_ADDITIONAL_CONFIRMATION"&&stage==="initial"){
        second=ui20PreviewValid(data,"high");
        if(second.confirmation_id===preview.confirmation_id||second.total_price!==preview.total_price||JSON.stringify(second.items)!==JSON.stringify(preview.items))
          throw new UIError("High-value confirmation changed.");
      }else{
        if(data?.order_placed!==true||data.order_mode!=="simulation"||!ui20Id(data.order_id)||data.total_price!==preview.total_price||data.user_id!==state.customerId)
          throw new UIError("Order placement not verified.");
        placed=data;
      }
    }catch(e){if(canUse(epoch))status.textContent="Order outcome not confirmed. Do not repeat this confirmation. Close the preview and inspect order history.";}
    finally{if(canUse(epoch)){state.loading=false;lockControls();cancel.disabled=false;}}
    if(!canUse(epoch))return;
    if(second){ui20CheckoutDialog(second,address,"high");return;}
    if(placed){ui20CloseCheckout();void refreshLiveCart(true);await ui20Open("orders","Simulated order placed successfully.");}
  });
  actions.append(cancel,confirm);dialog.append(status,actions);
  document.body.append(dialog);ui20Checkout=dialog;dialog.showModal();
}
function ui20CheckoutControl(data){
  return cartAction("Review & checkout →",ui20StartCheckout,data.is_empty||!data.is_valid||data.subtotal===null,"review",true);
}
// TWIGGY COMPLETE STEP 20 END

// TWIGGY DASHBOARD START
const panelTitles={dashboard:"Dashboard",chat:"AI assistant",discover:"Discover food",explore:"Explore restaurants",cart:"Your cart",orders:"Order history",profile:"Your preferences",addresses:"Delivery addresses",settings:"Account settings"};
let currentPanel="chat";
function selectNavigation(section){
  currentPanel=section;
  if(typeof orderFeedNavigation==="function")orderFeedNavigation(section);
  if(typeof voiceNavigation==="function")voiceNavigation(section);
  if(typeof liveCartNavigation==="function")liveCartNavigation(section);
  if(section!=="orders"&&typeof ui20StopTracking==="function")ui20StopTracking();
  for(const button of document.querySelectorAll("[data-section]")){
    if(button.dataset.section===section)button.setAttribute("aria-current","page");
    else button.removeAttribute("aria-current");
  }
}
function showChatView(){
  selectNavigation("chat");
  $("commerce-panel").replaceChildren();show("commerce-panel",false);
  show("thread",true);show("compose",true);show("rename",!!state.cid);
  setText("topbar-subtitle","Food discovery & ordering assistant");
  setText("conversation-title",state.conversations.find(c=>c.id===state.cid)?.title||"Your Genie");
  if(typeof refreshLiveCart==="function"&&state.token){renderLiveCart();void refreshLiveCart(true);}
}
function displayValue(value){
  if(value===null||value===undefined||value==="")return "Not set";
  if(typeof value==="string")return value;
  if(typeof value==="boolean")return value?"Yes":"No";
  if(typeof value==="number"&&Number.isFinite(value))return String(value);
  if(Array.isArray(value))return value.length?value.filter(v=>typeof v==="string").join(", "):"None saved";
  return "Unavailable";
}
function rupees(value){return typeof value==="number"&&Number.isFinite(value)?new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",maximumFractionDigits:2}).format(value):"Unavailable";}
function countValue(value){return Number.isSafeInteger(value)&&value>=0?String(value):"Unavailable";}
function addressRows(data){if(Array.isArray(data))return data;if(Array.isArray(data?.addresses))return data.addresses;throw new UIError("Address response could not be verified.");}
function objectResponse(data){if(!data||typeof data!=="object"||Array.isArray(data))throw new UIError("Response could not be verified.");return data;}
function listResponse(data,key){objectResponse(data);if(!Array.isArray(data[key]))throw new UIError("List could not be verified.");return data[key];}
function panelButton(label,callback,primary=false){
  const b=node("button",primary?"primary panel-button":"small-button panel-button",label);b.type="button";b.addEventListener("click",()=>{if(!state.loading&&!state.busy&&!state.pending&&state.token)callback();});return b;
}
function draftPrompt(prompt){showChatView();closeMenu();$("message-input").value=prompt;$("message-input").focus();}
function card(title,value,detail){
  const el=node("article","dashboard-card");el.append(node("span","card-label",title),node("strong","card-value",value));
  if(detail)el.append(node("p","card-detail",detail));return el;
}
function heading(title,subtitle){
  const el=node("div","panel-heading");el.append(node("h2","",title),node("p","",subtitle));return el;
}
function infoRows(fields){
  const dl=node("dl","info-rows");
  for(const [label,value] of fields){const row=node("div","info-row");row.append(node("dt","",label),node("dd","",value));dl.append(row);}return dl;
}
function errorCard(title){return card(title,"Unavailable","Could not load this information. Use Refresh to retry.");}
function listCard(title,subtitle,fields){
  const el=node("article","commerce-list-card");el.append(node("h3","",title),node("p","card-detail",subtitle),infoRows(fields));return el;
}
async function loadPart(path,validator){
  try{return {ok:true,data:validator(await api(path))};}catch(error){return {ok:false,error:safeError(error)};}
}
function dashboardMetrics(context,cart,orders){
  const p=context?.profile;
  return [
    ["Delivery city",context?displayValue(context.effective_city):"Unavailable",context?(context.requires_address?"Add a delivery address":"Customer context"):"Profile could not be loaded"],
    ["Meal budget",p?(p.preferred_budget==null?"Not set":rupees(p.preferred_budget)):"Unavailable","Saved preference"],
    ["Cart quantity",cart?countValue(cart.total_quantity):"Unavailable",cart?(cart.is_empty?"Your cart is empty":rupees(cart.subtotal)+" subtotal"):"Cart could not be loaded"],
    ["Orders",orders?countValue(orders.total_orders):"Unavailable","Simulated orders"]
  ];
}
function dashboardView(panel,c,cart,orders){
  const hero=node("section","dashboard-hero");
  const text=node("div","hero-copy");text.append(node("span","hero-kicker","YOUR FOOD COMPANION"),node("h2","","Hello, "+($("account-name").textContent.trim().split(/\s+/)[0]||"there")+"!"),node("p","","Discover food, compare options and plan a meal around your preferences."));
  text.append(panelButton("Ask your Genie →",()=>draftPrompt("Help me find a meal that suits my saved preferences."),true));hero.append(text,node("span","hero-mark","✳"));panel.append(hero);
  const grid=node("div","dashboard-grid");
  for(const [label,value,detail] of dashboardMetrics(c,cart,orders))grid.append(card(label,value,detail));panel.append(grid);
  panel.append(heading("Your shortcuts","Jump straight into your food journey."));
  const shortcuts=node("div","shortcut-grid");
  for(const [label,detail,section] of [["Discover food","Find personalized dishes","discover"],["Explore restaurants","Browse the catalog","explore"],["Review preferences","Diet, budget and allergens","profile"],["Check your cart","Review items and safety status","cart"],["Track orders","View simulated order history","orders"]]){
    const tile=panelButton(label+" →",()=>openPanel(section));tile.classList.add("shortcut");tile.append(node("small","",detail));shortcuts.append(tile);
  }panel.append(shortcuts);
}
async function openPanel(section){
  if(!Object.hasOwn(panelTitles,section)||!state.token||state.loading||state.busy||state.pending)return;
  if(section==="chat"){showChatView();closeMenu();return;}
  if(section==="cart"&&typeof openLiveCartPage==="function"){await openLiveCartPage();return;}
  if(["profile","addresses","orders"].includes(section)&&typeof ui20Open==="function"){await ui20Open(section);return;}
  if(section==="discover"){await openDiscoveryPanel();return;}
  if(section==="settings"){await openSettingsPanel();return;}
  const epoch=state.generation;state.loading=true;lockControls();selectNavigation(section);closeMenu();notice("");
  show("thread",false);show("compose",false);show("rename",false);show("commerce-panel",true);
  setText("conversation-title",panelTitles[section]);setText("topbar-subtitle","Twiggy Genie workspace");
  const panel=$("commerce-panel");panel.replaceChildren(node("p","panel-loading","Loading your information…"));panel.scrollTop=0;
  try{
    const results=await (async()=>{
      if(section==="dashboard")return Promise.all([loadPart("/profile/context",objectResponse),loadPart("/cart",objectResponse),loadPart("/orders?limit=1&offset=0",objectResponse)]);
      if(section==="profile")return [await loadPart("/profile/context",objectResponse)];
      if(section==="addresses")return [await loadPart("/profile/addresses",addressRows)];
      if(section==="cart")return [await loadPart("/cart",objectResponse)];
      if(section==="orders")return [await loadPart("/orders?limit=20&offset=0",objectResponse)];
      const ctx=await loadPart("/profile/context",objectResponse);
      const city=ctx.ok&&typeof ctx.data.effective_city==="string"?ctx.data.effective_city:"";
      const restaurants=await loadPart("/restaurants?city="+encodeURIComponent(city),objectResponse);
      return [restaurants,city];
    })();
    if(!canUse(epoch)||currentPanel!==section)return;
    panel.replaceChildren();
    const top=node("div","panel-toolbar");top.append(node("span","panel-toolbar-label",section==="dashboard"?"Overview":"Your workspace"),panelButton("Refresh",()=>openPanel(section)));panel.append(top);
    const [r,b,c]=results;
    if(section==="dashboard"){dashboardView(panel,r.ok?r.data:null,b.ok?b.data:null,c.ok?c.data:null);return;}
    if(!r.ok){panel.append(errorCard(panelTitles[section]));return;}
    const data=r.data;
    if(section==="profile"){
      const p=objectResponse(data.profile);
      panel.append(heading("Your saved preferences","These are used by the personalized assistant."),infoRows([["Preferred city",displayValue(p.preferred_city)],["Diet",displayValue(p.diet)],["Jain food",displayValue(p.jain_only)],["Allergens",displayValue(p.allergens)],["Disliked ingredients",displayValue(p.disliked_ingredients)],["Maximum spice",displayValue(p.max_spice)],["Budget",p.preferred_budget==null?"Not set":rupees(p.preferred_budget)],["Minimum rating",displayValue(p.min_rating)],["Preferred platform",displayValue(p.preferred_platform)]]));
    }else if(section==="addresses"){
      panel.append(heading("Delivery addresses","Your saved address book."));
      if(!data.length)panel.append(card("Address book","No saved addresses"));
      for(const a of data)panel.append(listCard(displayValue(a.label),a.is_default?"Default address":"Saved address",[["Address",displayValue([a.address_line1,a.address_line2].filter(Boolean).join(", "))],["City",displayValue(a.city)],["State",displayValue(a.state)],["Postal code",displayValue(a.postal_code??a.pincode)]]));
    }else if(section==="cart"){
      const items=listResponse(data,"items");
      panel.append(heading("Cart overview","Review the latest server-validated cart."),card("Subtotal",rupees(data.subtotal),countValue(data.total_quantity)+" items • "+(data.is_valid===true?"Cart valid":data.is_valid===false?"Review required":"Status unavailable")));
      if(!items.length)panel.append(card("Cart","No items"));
      for(const i of items)panel.append(listCard(displayValue(i.dish_name),displayValue(i.restaurant),[["Quantity",countValue(i.quantity)],["Line total",rupees(i.line_total)],["Status",i.is_valid===true?"Valid":i.is_valid===false?"Review required":"Unavailable"]]));
      panel.append(panelButton("Review with Genie →",()=>draftPrompt("Review my current cart, dietary restrictions and checkout readiness. Do not place an order."),true));
    }else if(section==="orders"){
      const orders=listResponse(data,"orders");
      panel.append(heading("Order history","Showing up to 20 recent orders. Orders are simulated."),card("Total orders",countValue(data.total_orders)));
      if(!orders.length)panel.append(card("History","No orders yet"));
      for(const o of orders)panel.append(listCard("Order "+displayValue(o.order_id),displayValue(o.status),[["Total",rupees(o.total_price)],["Items",countValue(o.total_quantity)],["Mode",displayValue(o.order_mode)],["Updated",displayValue(o.updated_at)]]));
    }else if(section==="explore"){
      const restaurants=listResponse(data,"restaurants");
      panel.append(heading("Restaurant catalog",b?"Showing restaurants in "+b+".":"Browsing all catalog cities."),node("p","panel-note","Catalog availability does not guarantee suitability for your dietary or allergy requirements."));
      if(!restaurants.length)panel.append(card("Restaurants","No matching restaurants"));
      for(const r of restaurants){
        const name=r.restaurant_name??r.name;
        const el=listCard(displayValue(name),displayValue(r.city),[["Rating",displayValue(r.rating)],["Cuisine",displayValue(r.cuisine)],["Availability",r.is_open===true||r.is_open===1?"Open":r.is_open===false||r.is_open===0?"Closed":"Unavailable"]]);
        const menuRestaurantId=r.restaurant_id??r.id;
        if(typeof menuRestaurantId==="string"&&menuRestaurantId.trim()&&typeof name==="string"&&name)
          el.append(panelButton("View menu & photos",()=>openRestaurantPhotoMenu(menuRestaurantId,name)));
        if(typeof name==="string"&&name)el.append(panelButton("Ask Genie about this restaurant",()=>draftPrompt("Help me explore "+name+" and check which dishes match my saved preferences.")));
        panel.append(el);
      }
    }
  }catch(error){if(canUse(epoch)){panel.replaceChildren(errorCard(panelTitles[section]),panelButton("Refresh",()=>openPanel(section)));}}
  finally{if(canUse(epoch)){state.loading=false;lockControls();}}
}
for(const b of document.querySelectorAll("[data-section]"))b.addEventListener("click",()=>openPanel(b.dataset.section));
// TWIGGY DASHBOARD END

// TWIGGY DISCOVERY START
const discoveryCities=["Delhi","Mumbai","Bengaluru","Hyderabad","Chennai","Pune"];
const dietLabels={"":"Any","veg":"Vegetarian","nonveg":"Non-vegetarian","egg":"Egg","eggetarian":"Eggetarian"};
function discoveryNumber(value,min,max=Infinity){
  return typeof value==="number"&&Number.isFinite(value)&&value>=min&&value<=max;
}
function discoveryTextList(value){return (value||"").split(",").map(v=>v.trim()).filter(Boolean);}
function buildDiscoveryRequest(fields){
  const query=fields.query.trim();
  if(query.length>200||/[\x00-\x1f\x7f]/.test(query))throw new UIError("Enter a search query of up to 200 printable characters.");
  const body={query,limit:50};
  if(fields.city)body.city=fields.city;
  if(fields.budget!==""){
    const budget=discoveryBudgetAmount(fields.budget);
    if(budget===null)throw new UIError("Enter a budget from ₹0.01 to ₹10,00,000 with at most two decimal places.");
    body.budget=budget;
  }
  if(fields.diet)body.diet=fields.diet;
  if(fields.jain)body.jain_only=true;
  body.allergens=discoveryTextList(fields.allergens);
  body.disliked_ingredients=discoveryTextList(fields.dislikes);
  const spice=Number(fields.spice),rating=Number(fields.rating);
  if(fields.spice===""||!Number.isInteger(spice)||!discoveryNumber(spice,0,5))throw new UIError("Spice must be a whole number from 0 to 5.");
  if(fields.rating===""||!discoveryNumber(rating,0,5))throw new UIError("Rating must be between 0 and 5.");
  body.max_spice=spice;body.min_rating=rating;
  return body;
}
function validateDiscoveryResult(data){
  objectResponse(data);
  if(!["success","no_matches","needs_input","unsupported_delivery_city"].includes(data.status)||
    !Array.isArray(data.recommendations)||!Array.isArray(data.required_fields)||
    !Number.isSafeInteger(data.total_recommendations)||data.total_recommendations!==data.recommendations.length||
    !Number.isSafeInteger(data.total_eligible)||data.total_eligible<data.total_recommendations||
    data.recommendations.length>50||data.order_placed!==false||
    data.external_platform_data_available!==false||data.price_scope!=="dish_price_only")
    throw new UIError("Recommendation response could not be verified.");
  objectResponse(data.preferences);
  if(data.status==="success"&&!data.recommendations.length||
    data.status!=="success"&&data.recommendations.length)
    throw new UIError("Recommendation status could not be verified.");
  const seen=new Set();
  for(const d of data.recommendations){
    if(!d||typeof d.dish_id!=="string"||!d.dish_id||seen.has(d.dish_id)||
      typeof d.dish_name!=="string"||!d.dish_name.trim()||
      typeof d.restaurant!=="string"||!d.restaurant.trim()||
      !discoveryNumber(d.price,0)||!discoveryNumber(d.rating,0,5)||
      !discoveryNumber(d.restaurant_rating,0,5)||!discoveryNumber(d.prep_minutes,0)||
      !discoveryNumber(d.recommendation_score,0,100)||!["veg","nonveg","egg"].includes(d.diet)||
      !d.safety_checks||typeof d.safety_checks!=="object"||
      d.safety_checks.allergens?.allowed!==true||d.safety_checks.jain?.allowed!==true||d.safety_checks.spice?.allowed!==true)
      throw new UIError("A recommendation could not be verified.");
    seen.add(d.dish_id);
  }
  return data;
}
function rankDiscovery(items,sort){
  const comparisons={recommended:(a,b)=>b.recommendation_score-a.recommendation_score,
    price:(a,b)=>a.price-b.price,rating:(a,b)=>b.rating-a.rating,fastest:(a,b)=>a.prep_minutes-b.prep_minutes};
  if(!Object.hasOwn(comparisons,sort))throw new UIError("Invalid sorting option.");
  return [...items].sort(comparisons[sort]);
}
function discoveryField(label,control){
  const el=node("label","discovery-field");el.append(node("span","",label),control);return el;
}
function discoveryInput(type,value="",placeholder=""){
  const input=node("input");input.type=type;input.value=String(value);input.placeholder=placeholder;return input;
}
function discoverySelect(options,value){
  const input=node("select");
  for(const [key,label] of options){const option=node("option","",label);option.value=key;input.append(option);}
  input.value=String(value);return input;
}
function numberAttributes(input,min,max,step){input.min=String(min);if(max!==null)input.max=String(max);input.step=String(step);return input;}

// TWIGGY PHOTO CATALOG START
const dishPhotoIndex=Object.freeze({
  "veg|aloo paratha": "aloo-paratha",
  "veg|aloo paratha (combo)": "aloo-paratha",
  "veg|aloo paratha (large)": "aloo-paratha",
  "veg|aloo paratha (regular)": "aloo-paratha",
  "veg|aloo paratha (special)": "aloo-paratha",
  "veg|bhel puri": "bhel-puri",
  "veg|bhel puri (combo)": "bhel-puri",
  "veg|bhel puri (large)": "bhel-puri",
  "veg|bhel puri (regular)": "bhel-puri",
  "veg|bhel puri (special)": "bhel-puri",
  "nonveg|butter chicken": "butter-chicken",
  "nonveg|butter chicken (combo)": "butter-chicken",
  "nonveg|butter chicken (large)": "butter-chicken",
  "nonveg|butter chicken (regular)": "butter-chicken",
  "nonveg|butter chicken (special)": "butter-chicken",
  "nonveg|chettinad chicken": "chettinad-chicken",
  "nonveg|chettinad chicken (combo)": "chettinad-chicken",
  "nonveg|chettinad chicken (large)": "chettinad-chicken",
  "nonveg|chettinad chicken (regular)": "chettinad-chicken",
  "nonveg|chettinad chicken (special)": "chettinad-chicken",
  "nonveg|chicken kathi roll": "chicken-kathi-roll",
  "nonveg|chicken kathi roll (combo)": "chicken-kathi-roll",
  "nonveg|chicken kathi roll (large)": "chicken-kathi-roll",
  "nonveg|chicken kathi roll (regular)": "chicken-kathi-roll",
  "nonveg|chicken kathi roll (special)": "chicken-kathi-roll",
  "veg|chilli paneer": "chilli-paneer",
  "veg|chilli paneer (combo)": "chilli-paneer",
  "veg|chilli paneer (large)": "chilli-paneer",
  "veg|chilli paneer (regular)": "chilli-paneer",
  "veg|chilli paneer (special)": "chilli-paneer",
  "egg|chocolate brownie": "chocolate-brownie",
  "egg|chocolate brownie (combo)": "chocolate-brownie",
  "egg|chocolate brownie (large)": "chocolate-brownie",
  "egg|chocolate brownie (regular)": "chocolate-brownie",
  "egg|chocolate brownie (special)": "chocolate-brownie",
  "veg|chole bhature": "chole-bhature",
  "veg|chole bhature (combo)": "chole-bhature",
  "veg|chole bhature (large)": "chole-bhature",
  "veg|chole bhature (regular)": "chole-bhature",
  "veg|chole bhature (special)": "chole-bhature",
  "nonveg|crab masala": "crab-masala",
  "nonveg|crab masala (combo)": "crab-masala",
  "nonveg|crab masala (large)": "crab-masala",
  "nonveg|crab masala (regular)": "crab-masala",
  "nonveg|crab masala (special)": "crab-masala",
  "veg|dabeli": "dabeli",
  "veg|dabeli (combo)": "dabeli",
  "veg|dabeli (large)": "dabeli",
  "veg|dabeli (regular)": "dabeli",
  "veg|dabeli (special)": "dabeli",
  "veg|dal makhani": "dal-makhani",
  "veg|dal makhani (combo)": "dal-makhani",
  "veg|dal makhani (large)": "dal-makhani",
  "veg|dal makhani (regular)": "dal-makhani",
  "veg|dal makhani (special)": "dal-makhani",
  "egg|egg biryani": "egg-biryani",
  "egg|egg biryani (combo)": "egg-biryani",
  "egg|egg biryani (large)": "egg-biryani",
  "egg|egg biryani (regular)": "egg-biryani",
  "egg|egg biryani (special)": "egg-biryani",
  "egg|egg fried rice": "egg-fried-rice",
  "egg|egg fried rice (combo)": "egg-fried-rice",
  "egg|egg fried rice (large)": "egg-fried-rice",
  "egg|egg fried rice (regular)": "egg-fried-rice",
  "egg|egg fried rice (special)": "egg-fried-rice",
  "nonveg|fish fry": "fish-fry",
  "nonveg|fish fry (combo)": "fish-fry",
  "nonveg|fish fry (large)": "fish-fry",
  "nonveg|fish fry (regular)": "fish-fry",
  "nonveg|fish fry (special)": "fish-fry",
  "veg|fruit custard": "fruit-custard",
  "veg|fruit custard (combo)": "fruit-custard",
  "veg|fruit custard (large)": "fruit-custard",
  "veg|fruit custard (regular)": "fruit-custard",
  "veg|fruit custard (special)": "fruit-custard",
  "nonveg|grilled chicken bowl": "grilled-chicken-bowl",
  "nonveg|grilled chicken bowl (combo)": "grilled-chicken-bowl",
  "nonveg|grilled chicken bowl (large)": "grilled-chicken-bowl",
  "nonveg|grilled chicken bowl (regular)": "grilled-chicken-bowl",
  "nonveg|grilled chicken bowl (special)": "grilled-chicken-bowl",
  "veg|gulab jamun": "gulab-jamun",
  "veg|gulab jamun (combo)": "gulab-jamun",
  "veg|gulab jamun (large)": "gulab-jamun",
  "veg|gulab jamun (regular)": "gulab-jamun",
  "veg|gulab jamun (special)": "gulab-jamun",
  "nonveg|hyderabadi chicken biryani": "hyderabadi-chicken-biryani",
  "nonveg|hyderabadi chicken biryani (combo)": "hyderabadi-chicken-biryani",
  "nonveg|hyderabadi chicken biryani (large)": "hyderabadi-chicken-biryani",
  "nonveg|hyderabadi chicken biryani (regular)": "hyderabadi-chicken-biryani",
  "nonveg|hyderabadi chicken biryani (special)": "hyderabadi-chicken-biryani",
  "veg|idli sambar": "idli-sambar",
  "veg|idli sambar (combo)": "idli-sambar",
  "veg|idli sambar (large)": "idli-sambar",
  "veg|idli sambar (regular)": "idli-sambar",
  "veg|idli sambar (special)": "idli-sambar",
  "veg|jeera rice": "jeera-rice",
  "veg|jeera rice (combo)": "jeera-rice",
  "veg|jeera rice (large)": "jeera-rice",
  "veg|jeera rice (regular)": "jeera-rice",
  "veg|jeera rice (special)": "jeera-rice",
  "veg|kadai paneer": "kadai-paneer",
  "veg|kadai paneer (combo)": "kadai-paneer",
  "veg|kadai paneer (large)": "kadai-paneer",
  "veg|kadai paneer (regular)": "kadai-paneer",
  "veg|kadai paneer (special)": "kadai-paneer",
  "nonveg|kung pao chicken": "kung-pao-chicken",
  "nonveg|kung pao chicken (combo)": "kung-pao-chicken",
  "nonveg|kung pao chicken (large)": "kung-pao-chicken",
  "nonveg|kung pao chicken (regular)": "kung-pao-chicken",
  "nonveg|kung pao chicken (special)": "kung-pao-chicken",
  "veg|lemon rice": "lemon-rice",
  "veg|lemon rice (combo)": "lemon-rice",
  "veg|lemon rice (large)": "lemon-rice",
  "veg|lemon rice (regular)": "lemon-rice",
  "veg|lemon rice (special)": "lemon-rice",
  "veg|masala dosa": "masala-dosa",
  "veg|masala dosa (combo)": "masala-dosa",
  "veg|masala dosa (large)": "masala-dosa",
  "veg|masala dosa (regular)": "masala-dosa",
  "veg|masala dosa (special)": "masala-dosa",
  "veg|medu vada": "medu-vada",
  "veg|medu vada (combo)": "medu-vada",
  "veg|medu vada (large)": "medu-vada",
  "veg|medu vada (regular)": "medu-vada",
  "veg|medu vada (special)": "medu-vada",
  "veg|millet khichdi": "millet-khichdi",
  "veg|millet khichdi (combo)": "millet-khichdi",
  "veg|millet khichdi (large)": "millet-khichdi",
  "veg|millet khichdi (regular)": "millet-khichdi",
  "veg|millet khichdi (special)": "millet-khichdi",
  "nonveg|mutton biryani": "mutton-biryani",
  "nonveg|mutton biryani (combo)": "mutton-biryani",
  "nonveg|mutton biryani (large)": "mutton-biryani",
  "nonveg|mutton biryani (regular)": "mutton-biryani",
  "nonveg|mutton biryani (special)": "mutton-biryani",
  "veg|mysore masala dosa": "mysore-masala-dosa",
  "veg|mysore masala dosa (combo)": "mysore-masala-dosa",
  "veg|mysore masala dosa (large)": "mysore-masala-dosa",
  "veg|mysore masala dosa (regular)": "mysore-masala-dosa",
  "veg|mysore masala dosa (special)": "mysore-masala-dosa",
  "veg|paneer biryani": "paneer-biryani",
  "veg|paneer biryani (combo)": "paneer-biryani",
  "veg|paneer biryani (large)": "paneer-biryani",
  "veg|paneer biryani (regular)": "paneer-biryani",
  "veg|paneer biryani (special)": "paneer-biryani",
  "veg|paneer butter masala": "paneer-butter-masala",
  "veg|paneer butter masala (combo)": "paneer-butter-masala",
  "veg|paneer butter masala (large)": "paneer-butter-masala",
  "veg|paneer butter masala (regular)": "paneer-butter-masala",
  "veg|paneer butter masala (special)": "paneer-butter-masala",
  "veg|paneer tikka salad": "paneer-salad",
  "veg|paneer tikka salad (combo)": "paneer-salad",
  "veg|paneer tikka salad (large)": "paneer-salad",
  "veg|paneer tikka salad (regular)": "paneer-salad",
  "veg|paneer tikka salad (special)": "paneer-salad",
  "veg|pani puri": "pani-puri",
  "veg|pani puri (combo)": "pani-puri",
  "veg|pani puri (large)": "pani-puri",
  "veg|pani puri (regular)": "pani-puri",
  "veg|pani puri (special)": "pani-puri",
  "veg|pav bhaji": "pav-bhaji",
  "veg|pav bhaji (combo)": "pav-bhaji",
  "veg|pav bhaji (large)": "pav-bhaji",
  "veg|pav bhaji (regular)": "pav-bhaji",
  "veg|pav bhaji (special)": "pav-bhaji",
  "veg|peanut chikki": "peanut-chikki",
  "veg|peanut chikki (combo)": "peanut-chikki",
  "veg|peanut chikki (large)": "peanut-chikki",
  "veg|peanut chikki (regular)": "peanut-chikki",
  "veg|peanut chikki (special)": "peanut-chikki",
  "nonveg|prawn curry": "prawn-curry",
  "nonveg|prawn curry (combo)": "prawn-curry",
  "nonveg|prawn curry (large)": "prawn-curry",
  "nonveg|prawn curry (regular)": "prawn-curry",
  "nonveg|prawn curry (special)": "prawn-curry",
  "veg|quinoa salad": "quinoa-salad",
  "veg|quinoa salad (combo)": "quinoa-salad",
  "veg|quinoa salad (large)": "quinoa-salad",
  "veg|quinoa salad (regular)": "quinoa-salad",
  "veg|quinoa salad (special)": "quinoa-salad",
  "veg|rasmalai": "rasmalai",
  "veg|rasmalai (combo)": "rasmalai",
  "veg|rasmalai (large)": "rasmalai",
  "veg|rasmalai (regular)": "rasmalai",
  "veg|rasmalai (special)": "rasmalai",
  "veg|rava upma": "rava-upma",
  "veg|rava upma (combo)": "rava-upma",
  "veg|rava upma (large)": "rava-upma",
  "veg|rava upma (regular)": "rava-upma",
  "veg|rava upma (special)": "rava-upma",
  "nonveg|rogan josh": "rogan-josh",
  "nonveg|rogan josh (combo)": "rogan-josh",
  "nonveg|rogan josh (large)": "rogan-josh",
  "nonveg|rogan josh (regular)": "rogan-josh",
  "nonveg|rogan josh (special)": "rogan-josh",
  "veg|schezwan fried rice": "schezwan-fried-rice",
  "veg|schezwan fried rice (combo)": "schezwan-fried-rice",
  "veg|schezwan fried rice (large)": "schezwan-fried-rice",
  "veg|schezwan fried rice (regular)": "schezwan-fried-rice",
  "veg|schezwan fried rice (special)": "schezwan-fried-rice",
  "veg|sprouts chaat": "sprouts-chaat",
  "veg|sprouts chaat (combo)": "sprouts-chaat",
  "veg|sprouts chaat (large)": "sprouts-chaat",
  "veg|sprouts chaat (regular)": "sprouts-chaat",
  "veg|sprouts chaat (special)": "sprouts-chaat",
  "veg|vada pav": "vada-pav",
  "veg|vada pav (combo)": "vada-pav",
  "veg|vada pav (large)": "vada-pav",
  "veg|vada pav (regular)": "vada-pav",
  "veg|vada pav (special)": "vada-pav",
  "veg|veg dum biryani": "veg-dum-biryani",
  "veg|veg dum biryani (combo)": "veg-dum-biryani",
  "veg|veg dum biryani (large)": "veg-dum-biryani",
  "veg|veg dum biryani (regular)": "veg-dum-biryani",
  "veg|veg dum biryani (special)": "veg-dum-biryani",
  "veg|veg hakka noodles": "veg-hakka-noodles",
  "veg|veg hakka noodles (combo)": "veg-hakka-noodles",
  "veg|veg hakka noodles (large)": "veg-hakka-noodles",
  "veg|veg hakka noodles (regular)": "veg-hakka-noodles",
  "veg|veg hakka noodles (special)": "veg-hakka-noodles",
  "veg|veg manchurian": "veg-manchurian",
  "veg|veg manchurian (combo)": "veg-manchurian",
  "veg|veg manchurian (large)": "veg-manchurian",
  "veg|veg manchurian (regular)": "veg-manchurian",
  "veg|veg manchurian (special)": "veg-manchurian",
  "veg|veg thali (coastal)": "veg-thali-coastal",
  "veg|veg thali (coastal) (combo)": "veg-thali-coastal",
  "veg|veg thali (coastal) (large)": "veg-thali-coastal",
  "veg|veg thali (coastal) (regular)": "veg-thali-coastal",
  "veg|veg thali (coastal) (special)": "veg-thali-coastal",
  "veg|paneer tikka": "paneer-tikka",
  "nonveg|chicken curry": "chicken-curry"
});
function photoCategory(dish){
  if(!dish || typeof dish.dish_name!=="string" || typeof dish.diet!=="string")return null;
  const key=dish.diet+"|"+dish.dish_name.trim().toLowerCase().replace(/\s+/g," ");
  return Object.hasOwn(dishPhotoIndex,key)?dishPhotoIndex[key]:null;
}
function dishPhoto(dish){
  const category=photoCategory(dish);
  const frame=node("figure",category?"dish-photo":"dish-photo dish-photo-empty");
  if(category){
    const picture=node("div","dish-photo-tile photo-"+category);
    picture.setAttribute("role","img");
    picture.setAttribute("aria-label","Illustrative photo of "+dish.dish_name);
    frame.append(picture,node("figcaption","dish-photo-caption","Illustrative photo"));
  }else{
    frame.append(node("span","","Photo unavailable"));
  }
  return frame;
}
// TWIGGY PHOTO CATALOG END
// TWIGGY RESTAURANT PHOTO MENU START
function menuDishRows(reply){
  objectResponse(reply);
  const rows=Array.isArray(reply.dishes)?reply.dishes:
    Array.isArray(reply.menu)?reply.menu:
    Array.isArray(reply.menu?.dishes)?reply.menu.dishes:null;
  if(!rows)throw new UIError("Restaurant menu response could not be verified.");
  return rows.map(d=>{
    if(!d||typeof d!=="object"||Array.isArray(d))throw new UIError("Invalid menu dish.");
    const dish_name=d.dish_name??d.name;
    const diet=d.diet??d.veg_type;
    if(typeof dish_name!=="string"||!dish_name.trim()||!["veg","nonveg","egg"].includes(diet))
      throw new UIError("Menu dish identity or dietary type could not be verified.");
    return {...d,dish_name,diet};
  });
}
async function openRestaurantPhotoMenu(restaurantId,restaurantName){
  if(!state.token||state.loading||state.busy||state.pending||currentPanel!=="explore")return;
  if(typeof restaurantId!=="string"||!restaurantId.trim()||restaurantId.length>128)return;
  const epoch=state.generation, panel=$("commerce-panel");
  state.loading=true;lockControls();
  panel.replaceChildren(node("p","panel-loading","Loading restaurant menu…"));
  try{
    const dishes=menuDishRows(await api("/restaurants/"+encodeURIComponent(restaurantId)+"/menu"));
    if(!canUse(epoch)||currentPanel!=="explore")return;
    const back=panelButton("← All restaurants",()=>openPanel("explore"));
    panel.replaceChildren(back,heading(restaurantName,"Full catalog menu • Illustrative photos"),
      node("p","panel-note","This menu is not filtered by your saved dietary or allergy preferences. Use Discover food or Genie for personalized safety checks."));
    if(!dishes.length){panel.append(card("Menu","No dishes available"));return;}
    const grid=node("div","dish-grid");
    for(const dish of dishes){
      const el=node("article","dish-card");
      const top=node("div","dish-card-top");
      top.append(node("span","dish-diet",dietLabels[dish.diet]),node("span","dish-rating",typeof dish.rating==="number"&&Number.isFinite(dish.rating)?"★ "+dish.rating.toFixed(1):"Rating unavailable"));
      el.append(dishPhoto(dish),top,node("h3","",dish.dish_name),
        node("strong","dish-price",rupees(dish.price)),
        infoRows([["Preparation",Number.isFinite(dish.prep_minutes)?dish.prep_minutes+" min":"Unavailable"],
          ["Catalog allergens",displayValue(dish.allergens)]]));
      if(typeof ui20AddControl==="function")el.append(ui20AddControl(dish));
      grid.append(el);
    }
    panel.append(grid);
  }catch(error){
    if(canUse(epoch)&&currentPanel==="explore"){
      panel.replaceChildren(panelButton("← All restaurants",()=>openPanel("explore")),errorCard("Restaurant menu"));
    }
  }finally{if(canUse(epoch)){state.loading=false;lockControls();}}
}
// TWIGGY RESTAURANT PHOTO MENU END


function dishCard(d){
  const el=node("article","dish-card");
  const top=node("div","dish-card-top");
  top.append(node("span","dish-diet",dietLabels[d.diet]),node("span","dish-rating","★ "+d.rating.toFixed(1)));
  el.append(dishPhoto(d),top,node("h3","",d.dish_name),node("p","dish-restaurant",d.restaurant),
    node("strong","dish-price",rupees(d.price)),
    infoRows([["Restaurant rating",d.restaurant_rating.toFixed(1)+" / 5"],
      ["Preparation",d.prep_minutes+" min"],["Recommendation score",d.recommendation_score.toFixed(1)+" / 100"],
      ["Spice level",displayValue(d.spice_level)],["Jain-friendly",displayValue(d.jain_friendly)],
      ["Catalog allergens",displayValue(d.allergens)]]),
    panelButton("Discuss this dish with Genie →",()=>draftPrompt("Tell me more about dish "+JSON.stringify(d.dish_name)+" (dish ID "+JSON.stringify(d.dish_id)+"). Check my saved preferences and ingredient information. Do not place an order."),true));
  if(typeof ui20AddControl==="function")el.append(ui20AddControl(d));
  return el;
}
// The API deliberately uses the lower of the saved and requested budgets.
function discoveryBudgetAmount(value){
  const text=String(value??"").trim();
  if(!/^\d+(?:\.\d{1,2})?$/.test(text))return null;
  const parsed=Number(text);
  return discoveryNumber(parsed,0.01,1000000)?parsed:null;
}
function discoveryBudgetInfo(saved,requested){
  const hasSaved=discoveryNumber(saved,0.01,1000000);
  const parsed=discoveryBudgetAmount(requested);
  const valid=parsed!==null;
  const effective=hasSaved?(valid?Math.min(saved,parsed):saved):(valid?parsed:null);
  return {saved:hasSaved?saved:null,requested:valid?parsed:null,effective,
    capped:hasSaved&&valid&&parsed>saved};
}
const discoveryExclusions=Object.freeze({
  invalid_dish_data:"Incomplete or invalid catalog data",
  invalid_diet_data:"Unverified dietary information",
  city_mismatch:"Outside the delivery city",
  over_budget:"Above the effective budget",
  below_minimum_rating:"Below the minimum rating",
  diet_mismatch:"Dietary preference mismatch",
  allergen_conflict_or_unverified:"Allergen conflict or unverified allergen information",
  jain_incompatible:"Jain preference mismatch",
  spice_incompatible:"Spice preference mismatch",
  disliked_ingredient_name_match:"Disliked ingredient name match"
});
function discoveryNoMatchDetails(data){
  const p=data.preferences;
  const rows=[["Effective city",displayValue(p.city)],["Effective budget",p.budget==null?"Not set":rupees(p.budget)],
    ["Diet",dietLabels[p.diet]??displayValue(p.diet)],["Jain required",displayValue(p.jain_only)],
    ["Excluded allergens",displayValue(p.allergens)],["Disliked ingredients",displayValue(p.disliked_ingredients)],
    ["Maximum spice",displayValue(p.max_spice)],["Minimum rating",displayValue(p.min_rating)]];
  const excluded=data.excluded_reasons;
  if(excluded&&typeof excluded==="object"&&!Array.isArray(excluded)){
    for(const [key,label] of Object.entries(discoveryExclusions)){
      if(Number.isSafeInteger(excluded[key])&&excluded[key]>0)rows.push([label,String(excluded[key])]);
    }
  }
  return rows;
}
function renderDiscoveryResults(container,data,sort,onAlternatives=null){
  container.replaceChildren();
  if(data.status==="needs_input"){
    const names={city:"city",budget:"budget",default_address:"default delivery address"};
    const required=data.required_fields.map(f=>names[f]).filter(Boolean);
    container.append(card("More information needed","Complete your search",required.length?"Please provide: "+required.join(", ")+".":"Please review your saved preferences and search filters."));return;
  }
  if(data.status==="unsupported_delivery_city"){
    container.append(card("Delivery not supported","Check your default address","The saved delivery city is not supported by the catalog."),panelButton("View addresses",()=>openPanel("addresses")));return;
  }
  if(data.status==="no_matches"){
    container.append(card("Search results","No suitable dishes found",
      "No catalog dish passed all active filters. Review the effective filters below. The catalog search may exclude dishes before individual exclusion counts are recorded."),
      infoRows(discoveryNoMatchDetails(data)));
    if(typeof onAlternatives==="function"&&typeof data.preferences.query==="string"&&data.preferences.query.trim())
      container.append(panelButton("Show other dishes within these filters",onAlternatives));
    container.append(panelButton("Review saved preferences",()=>openPanel("profile")));
    return;
  }
  const p=data.preferences;
  container.append(heading(data.total_recommendations+" recommendations","Showing "+data.total_recommendations+" of "+data.total_eligible+" eligible dishes. Sorting applies only to these recommendations."),
    infoRows([["Effective city",displayValue(p.city)],["Effective budget",rupees(p.budget)],["Diet",dietLabels[p.diet]??displayValue(p.diet)],
      ["Jain preference",displayValue(p.jain_only)],["Excluded allergens",displayValue(p.allergens)],
      ["Maximum spice",displayValue(p.max_spice)],["Minimum rating",displayValue(p.min_rating)],["Preferred platform",displayValue(data.preferred_platform)]]));
  const noticeBox=node("p","discovery-warning","Catalog dish prices only; delivery fees and external platform prices are not included. Full ingredients and cross-contamination are not verified. Confirm allergen and dietary information directly with the restaurant before ordering.");
  container.append(noticeBox);
  const grid=node("div","dish-grid");
  for(const d of rankDiscovery(data.recommendations,sort))grid.append(dishCard(d));
  container.append(grid);
}
async function openDiscoveryPanel(){
  const epoch=state.generation;
  state.loading=true;lockControls();selectNavigation("discover");closeMenu();notice("");
  show("thread",false);show("compose",false);show("rename",false);show("commerce-panel",true);
  setText("conversation-title","Discover food");setText("topbar-subtitle","Personalized recommendations");
  const panel=$("commerce-panel");panel.replaceChildren(node("p","panel-loading","Loading your saved preferences…"));panel.scrollTop=0;
  try{
    const ctx=objectResponse(await api("/profile/context"));
    if(!canUse(epoch)||currentPanel!=="discover")return;
    let p=objectResponse(ctx.profile);
    panel.replaceChildren(heading("Find your next favourite meal","Recommendations are filtered and ranked by Twiggy Genie's existing personalization service."));
    const prefs=node("div","discovery-saved");
    function renderSaved(){
      prefs.replaceChildren(node("strong","","Saved restrictions stay active"),node("span","", "Diet: "+(dietLabels[p.diet]??displayValue(p.diet))+" • Jain: "+displayValue(p.jain_only)+" • Allergens: "+displayValue(p.allergens)),
        node("span","","Disliked ingredients: "+displayValue(p.disliked_ingredients)+" • Budget: "+(p.preferred_budget==null?"Not set":rupees(p.preferred_budget))+" • Max spice: "+displayValue(p.max_spice)+" • Min rating: "+displayValue(p.min_rating)));
    }
    renderSaved();
    panel.append(prefs);
    const form=node("form","discovery-form"),fields=node("div","discovery-filters");
    const query=discoveryInput("search","","e.g. paneer, dosa, biryani");query.maxLength=200;
    form.append(discoveryField("Search dishes",query));
    const cityValue=typeof ctx.effective_city==="string"?ctx.effective_city:"";
    const cities=[["","Use saved city"],...discoveryCities.map(c=>[c,c])];
    if(cityValue&&!discoveryCities.includes(cityValue))cities.push([cityValue,cityValue]);
    const city=discoverySelect(cities,cityValue);city.disabled=ctx.has_default_address===true;
    const budget=numberAttributes(discoveryInput("number","","Use saved budget if available"),0.01,1000000,0.01);
    const diet=discoverySelect(Object.entries(dietLabels).filter(([k])=>k!=="eggetarian"||p.diet==="eggetarian"),p.diet||"");diet.disabled=!!p.diet;
    const spice=numberAttributes(discoveryInput("number",discoveryNumber(p.max_spice,0,5)?p.max_spice:5),0,5,1);
    const rating=numberAttributes(discoveryInput("number",discoveryNumber(p.min_rating,0,5)?p.min_rating:0),0,5,"any");
    const allergens=discoveryInput("text","","e.g. peanut, dairy");
    const dislikes=discoveryInput("text","","e.g. mushroom");allergens.maxLength=500;dislikes.maxLength=500;
    const jain=discoveryInput("checkbox");jain.checked=p.jain_only===true;jain.disabled=jain.checked;
    const sort=discoverySelect([["recommended","Best overall"],["price","Lowest price"],["rating","Highest rating"],["fastest","Fastest preparation"]],"recommended");
    const controls=[query,city,budget,diet,spice,rating,allergens,dislikes,jain,sort];
    const permanentlyDisabled=new Set(controls.filter(c=>c.disabled));
    fields.append(discoveryField("City",city),discoveryField("Maximum budget (INR)",budget),discoveryField("Diet",diet),
      discoveryField("Maximum spice (0–5)",spice),discoveryField("Minimum rating (0–5)",rating),
      discoveryField("Additional allergens (comma separated)",allergens),discoveryField("Additional disliked ingredients",dislikes),
      discoveryField("Jain food required",jain),discoveryField("Sort results",sort));
    form.append(fields);
    const budgetBox=node("div","discovery-budget");
    const budgetStatus=node("p","discovery-budget-status","");
    budgetStatus.setAttribute("role","status");
    const budgetAction=node("button","small-button","Update saved budget");
    budgetAction.type="button";
    budgetBox.append(budgetStatus,budgetAction);
    const budgetNotice=node("p","discovery-budget-status","");
    budgetNotice.setAttribute("role","status");
    budgetBox.append(budgetNotice);
    form.append(budgetBox);
    const submit=node("button","primary discovery-submit","Find recommendations");submit.type="submit";form.append(submit);
    const results=node("section","discovery-results");results.setAttribute("aria-live","polite");
    panel.append(form,results);
    let latest=null;
    function refreshBudget(){
      const b=discoveryBudgetInfo(p.preferred_budget,budget.value);
      budgetStatus.textContent="Effective maximum: "+(b.effective===null?"Enter a budget":rupees(b.effective))+
        (b.capped?". Your saved budget of "+rupees(b.saved)+" is lower than your search budget of "+rupees(b.requested)+". Update it explicitly if you want to search at the higher amount.":"." );
      budgetBox.classList?.toggle("budget-capped",b.capped);
      budgetAction.hidden=!b.capped;
      budgetAction.disabled=!b.capped||state.loading||state.busy||!!state.pending;
      budgetAction.textContent=b.capped?"Set saved budget to "+rupees(b.requested):"Update saved budget";
    }
    refreshBudget();
    budget.addEventListener("input",()=>{budgetNotice.textContent="";refreshBudget();});
    budgetAction.addEventListener("click",async()=>{
      if(!canUse(epoch)||currentPanel!=="discover"||state.loading||state.busy||state.pending)return;
      const b=discoveryBudgetInfo(p.preferred_budget,budget.value);
      if(!b.capped)return;
      if(!window.confirm("Change your saved meal budget from "+rupees(b.saved)+" to "+rupees(b.requested)+"? This also applies to future recommendations and cart checks. No dietary or allergy settings will change."))return;
      state.loading=true;lockControls();submit.disabled=true;
      budgetAction.disabled=true;for(const c of controls)c.disabled=true;
      budgetNotice.textContent="Updating saved budget…";
      try{
        const updated=ui20Owner(await api("/profile",{method:"PATCH",body:{preferred_budget:b.requested}}));
        if(!canUse(epoch)||currentPanel!=="discover")return;
        if(updated.preferred_budget!==b.requested)throw new UIError("Saved budget update could not be verified.");
        p=updated;latest=null;results.replaceChildren();renderSaved();
        budgetNotice.textContent="Saved budget updated. Select Find recommendations to search again.";
      }catch(error){
        if(canUse(epoch)&&currentPanel==="discover")budgetNotice.textContent="Budget update not confirmed. "+safeError(error)+" Refresh before retrying.";
      }finally{
        if(canUse(epoch)&&currentPanel==="discover"){
          state.loading=false;lockControls();submit.disabled=false;
          for(const c of controls)c.disabled=permanentlyDisabled.has(c);
          refreshBudget();
        }
      }
    });
    function showAlternatives(){
      if(!canUse(epoch)||currentPanel!=="discover"||state.loading||state.busy||state.pending)return;
      query.value="";form.requestSubmit();
    }
    sort.addEventListener("change",()=>{if(latest&&canUse(epoch)&&currentPanel==="discover"&&!state.loading)renderDiscoveryResults(results,latest,sort.value,showAlternatives);});
    form.addEventListener("submit",async event=>{
      event.preventDefault();
      if(!canUse(epoch)||currentPanel!=="discover"||state.loading||state.busy||state.pending)return;
      latest=null;results.replaceChildren();
      let body;
      try{
        body=buildDiscoveryRequest({query:query.value,city:city.disabled?"":city.value,budget:budget.value,
          diet:diet.disabled?"":diet.value,jain:jain.checked,allergens:allergens.value,dislikes:dislikes.value,
          spice:spice.value,rating:rating.value});
      }catch(error){results.append(node("p","error",safeError(error)));return;}
      state.loading=true;lockControls();submit.disabled=true;budgetAction.disabled=true;
      for(const c of controls)c.disabled=true;
      results.append(node("p","panel-loading","Finding recommendations…"));
      try{
        const data=validateDiscoveryResult(await api("/profile/recommendations",{method:"POST",body}));
        if(!canUse(epoch)||currentPanel!=="discover")return;
        latest=data;renderDiscoveryResults(results,data,sort.value,showAlternatives);
      }catch(error){
        if(canUse(epoch)&&currentPanel==="discover")results.replaceChildren(node("p","error",safeError(error)+" Review the filters or retry the search."));
      }finally{
        if(canUse(epoch)&&currentPanel==="discover"){
          state.loading=false;lockControls();submit.disabled=false;
          for(const c of controls)c.disabled=permanentlyDisabled.has(c);
          refreshBudget();
        }
      }
    });
  }catch(error){
    if(canUse(epoch)&&currentPanel==="discover")panel.replaceChildren(errorCard("Saved preferences"),panelButton("Retry",()=>openPanel("discover")));
  }finally{if(canUse(epoch)&&currentPanel==="discover"){state.loading=false;lockControls();}}
}
// TWIGGY DISCOVERY END

// TWIGGY ACCOUNT SETTINGS START
function validDeletionConfirmation(password,confirmation){
  return typeof password==="string"&&password.length>=1&&password.length<=128&&confirmation==="DELETE";
}
function validDeletionResult(reply){return reply?.status==="deleted";}
async function openSettingsPanel(){
  const epoch=state.generation;state.loading=true;lockControls();selectNavigation("settings");closeMenu();notice("");
  show("thread",false);show("compose",false);show("rename",false);show("commerce-panel",true);
  setText("conversation-title","Account settings");setText("topbar-subtitle","Manage your account");
  const panel=$("commerce-panel");panel.replaceChildren(node("p","panel-loading","Loading account information…"));panel.scrollTop=0;
  try{
    const user=objectResponse(await api("/auth/me"));
    if(!canUse(epoch)||currentPanel!=="settings")return;
    if(typeof user.full_name!=="string"||typeof user.email!=="string"||user.is_active!==true)throw new UIError("Account information could not be verified.");
    panel.replaceChildren(heading("Account settings","Review your account and manage access."),
      infoRows([["Name",user.full_name],["Email",user.email],["Account status","Active"]]),
      panelButton("Sign out",()=>signOut()));
    const danger=node("section","account-danger");
    danger.append(node("h2","","Delete account"),node("p","","Permanently remove your account, saved preferences, addresses, cart, simulated order history and AI conversations. This action cannot be undone."),
      node("p","card-detail","Finish any active orders and resolve unfinished AI actions before deleting."));
    const form=node("form","account-delete-form");
    const password=discoveryInput("password","","Current password");password.required=true;password.maxLength=128;password.autocomplete="current-password";
    const reveal=node("button","small-button","Show password");reveal.type="button";reveal.setAttribute("aria-pressed","false");
    reveal.addEventListener("click",()=>{const visible=password.type==="password";password.type=visible?"text":"password";reveal.textContent=visible?"Hide password":"Show password";reveal.setAttribute("aria-pressed",String(visible));});
    const confirm=discoveryInput("text","","DELETE");confirm.required=true;confirm.maxLength=6;confirm.autocomplete="off";
    const submit=node("button","account-delete-button","Permanently delete my account");submit.type="submit";submit.disabled=true;
    const status=node("p","error","");status.setAttribute("role","alert");
    const update=()=>{submit.disabled=state.loading||!validDeletionConfirmation(password.value,confirm.value);};
    password.addEventListener("input",update);confirm.addEventListener("input",update);
    form.append(discoveryField("Current password",password),reveal,discoveryField("Type DELETE to confirm",confirm),submit,status);
    danger.append(form);panel.append(danger);
    form.addEventListener("submit",async event=>{
      event.preventDefault();
      if(!canUse(epoch)||currentPanel!=="settings"||state.loading||state.busy||state.pending||!validDeletionConfirmation(password.value,confirm.value))return;
      const credentials={password:password.value,confirmation:confirm.value};
      password.value="";confirm.value="";password.type="password";reveal.textContent="Show password";reveal.setAttribute("aria-pressed","false");
      state.loading=true;lockControls();submit.disabled=true;password.disabled=true;confirm.disabled=true;reveal.disabled=true;
      status.textContent="Deleting account safely…";
      try{
        const reply=await api("/auth/account/delete",{method:"POST",body:credentials});
        if(!canUse(epoch))return;
        if(!validDeletionResult(reply))throw new UIError("Deletion outcome could not be confirmed. Sign out and check whether your account still exists.");
        signOut();setText("auth-success","Your account has been deleted.");show("auth-success",true);
      }catch(error){if(canUse(epoch)&&currentPanel==="settings")status.textContent=error instanceof UIError?safeError(error):"Deletion outcome is uncertain. Sign out and check whether your account still exists before trying again.";}
      finally{
        credentials.password="";
        if(canUse(epoch)&&currentPanel==="settings"){state.loading=false;lockControls();password.disabled=false;confirm.disabled=false;reveal.disabled=false;update();}
      }
    });
  }catch(error){if(canUse(epoch)&&currentPanel==="settings")panel.replaceChildren(errorCard("Account information"),panelButton("Retry",()=>openPanel("settings")));}
  finally{if(canUse(epoch)&&currentPanel==="settings"){state.loading=false;lockControls();}}
}
// TWIGGY ACCOUNT SETTINGS END


// TWIGGY LIVE ORDER FEED START
const orderStages=["PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED"];
const orderStageNames={PLACED:"Order placed",ACCEPTED:"Restaurant accepted",PREPARING:"Preparing food",OUT_FOR_DELIVERY:"Out for delivery",DELIVERED:"Delivered",CANCELLED:"Cancelled"};
let orderFeed=null;

function validateOrderFeed(payload,customer){
  if(!payload||payload.user_id!==customer||payload.order_mode!=="simulation"||
    !Number.isSafeInteger(payload.active_count)||payload.active_count<0||
    !Array.isArray(payload.orders)||payload.orders.length>25)throw new UIError("Invalid order feed.");
  const seen=new Set();let active=0,terminal=0;
  for(const order of payload.orders){
    if(!order||!validId(order.order_id)||seen.has(order.order_id)||!Object.hasOwn(orderStageNames,order.status)||
      !Array.isArray(order.history)||!order.history.length||order.history.length>5)throw new UIError("Invalid order state.");
    seen.add(order.order_id);
    for(const entry of order.history){
      if(!entry||!Object.hasOwn(orderStageNames,entry.status)||typeof entry.created_at!=="string"||
          !/^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:Z|\+00:00)?$/.test(entry.created_at))throw new UIError("Invalid status history.");
    }
    const actual=order.history.map(entry=>entry.status);
    const expected=order.status==="CANCELLED"?[...orderStages.slice(0,actual.length-1),"CANCELLED"]:orderStages.slice(0,orderStages.indexOf(order.status)+1);
    if(actual.length!==expected.length||actual.some((s,i)=>s!==expected[i])||(order.status==="CANCELLED"&&![2,3].includes(actual.length)))throw new UIError("Invalid order progression.");
    if(["DELIVERED","CANCELLED"].includes(order.status))terminal++;else active++;
  }
  if(active!==Math.min(20,payload.active_count)||terminal>5)throw new UIError("Invalid order count.");
  return payload;
}
// Completion notifications are scoped to this signed-in session. Initial
// historical orders never create a banner, and dismissal is not an order action.
const observedActiveOrders=new Set(), completedOrderNotices=new Map();
function updateOrderNotices(snapshot){
  for(const order of snapshot.orders){
    if(order.status==="DELIVERED"||order.status==="CANCELLED"){
      if(observedActiveOrders.delete(order.order_id)&&order.status==="DELIVERED")
        completedOrderNotices.set(order.order_id,order);
    }else observedActiveOrders.add(order.order_id);
  }
}
function renderCompletedOrders(){
  const panel=$("order-completed-banner");const children=[];
  for(const [id,order] of completedOrderNotices){
    const banner=node("div","completed-order-card");
    const details=node("div","completed-order-copy");
    details.append(node("strong","","✓ Order delivered"),node("span","","Simulated order "+id.slice(0,8)));
    const close=node("button","small-button completed-close","×");close.type="button";
    close.title="Dismiss delivered notification";close.setAttribute("aria-label","Dismiss delivered notification");
    close.addEventListener("click",()=>{completedOrderNotices.delete(id);renderCompletedOrders();});
    banner.append(details,close);children.push(banner);
  }
  panel.replaceChildren(...children);panel.hidden=children.length===0;
}
function renderOrderFeed(snapshot,connected){
  const panel=$("live-order-updates");
  const active=snapshot?.orders.filter(order=>!["DELIVERED","CANCELLED"].includes(order.status))||[];
  if(currentPanel!=="dashboard"||active.length===0){
    panel.hidden=true;panel.replaceChildren();return;
  }
  const title=node("div","order-feed-header");
  title.append(node("strong","","Live orders · "+snapshot.active_count),
    node("span","order-feed-connection",connected?"Live · Simulation":"Reconnecting · Last verified status"));
  const children=[title];
  for(const order of active){
    const card=node("article","order-feed-card");
    card.append(node("strong","order-feed-state",orderStageNames[order.status]),node("p","card-detail","Simulated order "+order.order_id.slice(0,8)));
    const progress=node("div","order-progress");progress.setAttribute("role","progressbar");
    progress.setAttribute("aria-label","Order status");progress.setAttribute("aria-valuemin","0");
    progress.setAttribute("aria-valuemax","5");progress.setAttribute("aria-valuenow",String(orderStages.indexOf(order.status)+1));
    for(let i=0;i<orderStages.length;i++)progress.append(node("span",i<=orderStages.indexOf(order.status)?"done":""));
    card.append(progress);
    const track=node("button","small-button order-feed-track","Track order →");track.type="button";
    track.addEventListener("click",async()=>{await openPanel("orders");if(currentPanel==="orders"&&state.token)await ui20Track(order.order_id);});card.append(track);children.push(card);
  }
  if(snapshot.active_count>20)children.push(node("p","card-detail","Showing 20 active orders. Open Orders for the complete history."));
  panel.replaceChildren(...children);panel.hidden=false;
}
function stopOrderFeed(){
  const previous=orderFeed;orderFeed=null;
  if(previous){previous.controller?.abort();clearTimeout(previous.retry);clearTimeout(previous.watchdog);}
  observedActiveOrders.clear();completedOrderNotices.clear();
  for(const id of ["live-order-updates","order-completed-banner"]){
    const panel=$(id);if(panel){panel.replaceChildren();panel.hidden=true;}
  }
}
function orderFeedNavigation(section){
  if(!state.token||!state.customerId){stopOrderFeed();return;}
  if(orderFeed){renderOrderFeed(orderFeed.snapshot,orderFeed.connected);renderCompletedOrders();return;}
  const feed={epoch:state.generation,customer:state.customerId,snapshot:null,connected:false,retry:null,watchdog:null,controller:null,delay:1000};
  orderFeed=feed;void followOrderFeed(feed);
}
async function followOrderFeed(feed){
  const current=()=>orderFeed===feed&&canUse(feed.epoch)&&state.customerId===feed.customer;
  if(!current())return;
  const controller=new AbortController();feed.controller=controller;
  const watch=()=>{clearTimeout(feed.watchdog);feed.watchdog=setTimeout(()=>controller.abort(),18000);};
  watch();
  try{
    const response=await fetch("/orders/live/stream",{headers:{Accept:"text/event-stream",Authorization:"Bearer "+state.token},
      signal:controller.signal,cache:"no-store",credentials:"same-origin",redirect:"error"});
    if(!current())return;
    if(response.status===401){signOut("Your session has expired. Please sign in again.");return;}
    await readSSE(response,({event,payload})=>{
      if(!current())return;
      watch();
      if(event==="orders"){
        feed.snapshot=validateOrderFeed(payload,feed.customer);feed.delay=1000;feed.connected=true;
        updateOrderNotices(feed.snapshot);renderCompletedOrders();renderOrderFeed(feed.snapshot,true);
      }else if(event==="heartbeat"){
        if(!feed.snapshot||Object.keys(payload).length)throw new UIError("Unexpected order heartbeat.");
      }else if(event==="unavailable"){
        if(payload.code==="AUTH_REQUIRED"){signOut("Your session has expired. Please sign in again.");return;}
        throw new UIError("Order feed unavailable.");
      }else throw new UIError("Unexpected order event.");
    });
  }catch(_){/* Last verified state is retained, not represented as live. */}
  finally{
    clearTimeout(feed.watchdog);
    controller.abort();
    if(current()){
      feed.connected=false;renderOrderFeed(feed.snapshot,false);
      feed.retry=setTimeout(()=>{void followOrderFeed(feed);},feed.delay);
      feed.delay=Math.min(feed.delay*2,15000);
    }
  }
}
// TWIGGY LIVE ORDER FEED END

// TWIGGY VOICE START
// Dictation is manual by default; opt-in talk mode sends non-approval requests.
const voiceState={recognition:null,playback:null,consented:false,talk:false,onlineReplies:false,restart:null,replyHeard:false,idleErrors:0};
const voiceLangs=new Set(["en-IN","hi-IN"]);
function voiceLocale(value){return voiceLangs.has(value)?value:"en-IN";}
function recognitionClass(){return window.SpeechRecognition||window.webkitSpeechRecognition||null;}
function validVoiceSession(epoch,cid){
  return canUse(epoch)&&state.cid===cid&&currentPanel==="chat"&&!state.busy&&!state.loading&&!state.pending;
}
function voiceStatus(value){setText("voice-status",value);show("voice-status",!!value);}
function voiceControls(locked=false){
  const button=$("voice-mic");
  const supported=!!recognitionClass()&&window.isSecureContext===true;
  if(locked){stopAllVoice();}
  button.disabled=!voiceState.talk&&(locked||!state.token||currentPanel!=="chat"||!supported||voiceState.recognition?.stopping===true);
  button.textContent=voiceState.talk?"Stop talk mode":voiceState.recognition?"Stop microphone":"🎙 Speak";
  button.setAttribute("aria-pressed",String(!!voiceState.recognition||voiceState.talk));
  button.title=supported?(voiceState.talk?"Speak a request; Genie will reply automatically":"Dictate a message to review before sending"):"Speech recognition is unavailable in this browser or insecure context.";
  if(!supported&&state.token&&currentPanel==="chat"&&!locked&&!voiceState.playback&&!$("voice-status").textContent)voiceStatus("Voice input is not supported here. You can still type and listen to replies.");
  $("voice-language").disabled=locked||!!voiceState.recognition||!!voiceState.playback;
  $("voice-talk-mode").disabled=locked&&!voiceState.talk;
  $("voice-online-replies").disabled=locked||!!voiceState.playback;
}
function stopRecognition(message=""){
  const run=voiceState.recognition;
  voiceState.recognition=null;
  if(run){
    clearTimeout(run.timer);
    try{run.api.abort();}catch(_){}
  }
  if(message)voiceStatus(message);
}
function stopPlayback(message=""){
  const run=voiceState.playback;
  voiceState.playback=null;
  if(run){
    clearTimeout(run.timer);
    run.button.textContent="Listen";run.button.setAttribute("aria-pressed","false");
    try{window.speechSynthesis.cancel();}catch(_){}
  }
  if(message)voiceStatus(message);
}
function stopAllVoice(reset=false){
  clearTimeout(voiceState.restart);voiceState.restart=null;
  stopRecognition();stopPlayback();voiceStatus("");
  if(reset){voiceState.replyHeard=false;voiceState.idleErrors=0;}
  if(reset){voiceState.consented=false;voiceState.talk=false;voiceState.onlineReplies=false;$("voice-talk-mode").checked=false;$("voice-online-replies").checked=false;$("voice-language").value="en-IN";}
}
function voiceNavigation(section){
  if(section!=="chat")endTalkMode("");
  voiceControls(state.loading||state.busy||!!state.pending);
}
function voiceDraft(base,transcript){
  if(typeof base!=="string"||typeof transcript!=="string")return null;
  const spoken=transcript.replace(/[\u0000-\u001f\u007f]/g," ").trim();
  if(!spoken)return null;
  const joined=(base.trim()?base.trimEnd()+" ":"")+spoken;
  return joined.length<=4000?joined:null;
}
function recognitionError(code){
  return {"not-allowed":"Microphone permission denied. Allow it in browser site settings or type your message.",
    "service-not-allowed":"Browser speech service unavailable. Type your message instead.",
    "no-speech":"No speech detected. Try again or type.",
    "audio-capture":"No available microphone. Check your device.",
    "network":"Browser speech recognition service could not connect. Try typing.",
    "language-not-supported":"This recognition language is unavailable. Choose another language.",
    "aborted":"Microphone stopped."}[code]||"Speech recognition failed. Type your message instead.";
}
function endTalkMode(message="Talk mode stopped."){
  voiceState.talk=false;voiceState.replyHeard=false;voiceState.idleErrors=0;
  $("voice-talk-mode").checked=false;stopAllVoice();voiceStatus(message);voiceControls(state.loading||state.busy||!!state.pending);
}
function voiceCommand(text){
  const t=text.normalize("NFKC").toLowerCase().trim().replace(/[.!।]+$/,"").trim().replace(/\s+/g," ");
  if(/^(?:stop|stop talking|stop listening|stop talk mode|talk mode (?:off|stop)|turn off talk mode|बंद करो|टॉक मोड बंद करो|talk mode band karo)$/.test(t))return "stop";
  if(/^(?:talk mode on|start talk mode|turn on talk mode|start talking|टॉक मोड चालू करो|talk mode chalu karo)$/.test(t))return "start";
  return null;
}
function handleVoiceCommand(text){
  const command=voiceCommand(text);
  if(!command)return false;
  if(command==="stop"){endTalkMode();return true;}
  if(!voiceState.talk)startTalkMode();
  else scheduleTalkListen();
  return true;
}
function scheduleTalkListen(delay=450){
  clearTimeout(voiceState.restart);voiceState.restart=null;
  if(!voiceState.talk||document.hidden||!validVoiceSession(state.generation,state.cid)||voiceState.recognition||voiceState.playback)return;
  const epoch=state.generation,cid=state.cid;
  voiceState.restart=setTimeout(()=>{
    voiceState.restart=null;
    if(voiceState.talk&&!document.hidden&&validVoiceSession(epoch,cid)&&!voiceState.recognition&&!voiceState.playback&&!$("message-input").value.trim())startVoiceRecognition();
  },delay);
}
function startTalkMode(){
  if(!validVoiceSession(state.generation,state.cid))return;
  if($("message-input").value.trim()){endTalkMode("Finish or clear your draft before starting Talk mode.");return;}
  voiceState.talk=true;voiceState.replyHeard=false;voiceState.idleErrors=0;
  $("voice-talk-mode").checked=true;
  startVoiceRecognition();
}
function voiceMicClick(){
  if(voiceState.talk){endTalkMode();return;}
  startVoiceRecognition();
}
function startVoiceRecognition(){
  const old=voiceState.recognition;
  if(old){
    if(old.stopping)return;
    old.stopping=true;voiceStatus("Finishing recognition…");voiceControls();
    try{old.api.stop();}catch(_){stopRecognition("Microphone stopped.");voiceControls();}
    return;
  }
  if(!validVoiceSession(state.generation,state.cid))return;
  const Speech=recognitionClass();
  if(!Speech||window.isSecureContext!==true){endTalkMode("Speech input is unavailable. Use the keyboard.");return;}
  if(!voiceState.consented){
    if(!window.confirm("Your browser may send microphone audio to its speech recognition service. Talk mode listens automatically after replies and sends requests, including clear spoken confirmations after a reply. Never dictate passwords. Continue?")){endTalkMode("Microphone permission not granted.");return;}
    voiceState.consented=true;
  }
  stopPlayback();
  let api;
  try{api=new Speech();}catch(_){endTalkMode("Speech input could not start.");return;}
  const run={api,epoch:state.generation,cid:state.cid,base:$("message-input").value,final:new Map(),timer:null,stopping:false};
  voiceState.recognition=run;
  const active=()=>voiceState.recognition===run&&validVoiceSession(run.epoch,run.cid);
  const finish=message=>{
    if(voiceState.recognition!==run)return;
    clearTimeout(run.timer);voiceState.recognition=null;
    voiceStatus(message);voiceControls(state.loading||state.busy||!!state.pending);
  };
  api.lang=voiceLocale($("voice-language").value);api.continuous=false;api.interimResults=false;api.maxAlternatives=1;
  api.onstart=()=>{if(active())voiceStatus(voiceState.talk?"Listening… Say Stop or Talk mode off to finish.":"Listening… Speak clearly. Nothing is sent automatically.");};
  api.onresult=e=>{
    if(!active())return;
    for(let i=0;i<e.results.length;i++){
      const r=e.results[i];if(r?.isFinal&&typeof r[0]?.transcript==="string")run.final.set(i,r[0].transcript);
    }
  };
  api.onerror=e=>{if(active()){
    if(voiceState.talk&&e.error==="no-speech"){
      stopRecognition("Still listening…");voiceState.idleErrors++;
      scheduleTalkListen(Math.min(5000,450*voiceState.idleErrors));
    }else if(voiceState.talk)endTalkMode(recognitionError(e.error));
    else{stopRecognition(recognitionError(e.error));voiceControls();}
  }};
  api.onend=()=>{
    if(!active()){if(voiceState.recognition===run){stopRecognition();voiceControls();}return;}
    const transcript=[...run.final.entries()].sort((a,b)=>a[0]-b[0]).map(x=>x[1]).join(" ");
    if($("message-input").value!==run.base){finish("Draft changed while listening. Your typed text was kept.");if(voiceState.talk)endTalkMode("Talk mode paused for your typed draft.");return;}
    const draft=voiceDraft(run.base,transcript);
    if(draft===null){
      finish(transcript.trim()?"Transcript exceeds the message limit. Try a shorter phrase.":"No speech detected. Try again or type.");
      if(voiceState.talk)scheduleTalkListen(800);
      return;
    }
    if(run.base.trim()===""&&voiceCommand(draft)){
      finish("");handleVoiceCommand(draft);return;
    }
    $("message-input").value=draft;
    finish("Transcript ready. Review and edit it, then press Send.");
    if(voiceState.talk&&run.base.trim()===""){
      voiceState.idleErrors=0;
      if(voiceMaySendLive(draft)){
        voiceStatus("Sending your spoken request…");dispatchSpokenDraft();
      }else{
        $("message-input").value="";
        if(voiceContainsCredential(draft)){endTalkMode("Sensitive speech was not sent. Talk mode stopped.");return;}
        voiceStatus("Please repeat clearly. For an approval after a spoken proposal, say yes, approve it or no.");
        scheduleTalkListen(700);
      }
    }else $("message-input").focus();
  };
  run.timer=setTimeout(()=>{
    if(voiceState.recognition===run){stopRecognition("Microphone timed out. Try a shorter phrase.");voiceControls();if(voiceState.talk)scheduleTalkListen(600);}
  },25000);
  try{api.start();voiceStatus("Starting microphone…");voiceControls();}catch(_){endTalkMode("Microphone could not start. Check browser permissions.");}
}
function pickLocalVoice(voices,locale){
  if(!Array.isArray(voices))return null;
  const lang=voiceLocale(locale).toLowerCase(),prefix=lang.split("-")[0];
  const local=voices.filter(v=>v&&v.localService===true&&typeof v.lang==="string");
  return local.find(v=>v.lang.toLowerCase()===lang)||local.find(v=>v.lang.toLowerCase().split("-")[0]===prefix)||null;
}
function speechChunks(text){
  const words=text.trim().split(/\s+/),chunks=[];let pending="";
  for(const word of words){
    if(pending&&pending.length+word.length+1>180){chunks.push(pending);pending="";}
    if(word.length>180){if(pending){chunks.push(pending);pending="";}for(let i=0;i<word.length;i+=180)chunks.push(word.slice(i,i+180));}
    else pending+=(pending?" ":"")+word;
  }
  if(pending)chunks.push(pending);
  return chunks;
}
function speakReply(entry,turn){
  if(voiceState.playback?.button===entry.speechButton){if(voiceState.talk)endTalkMode();else{stopPlayback("Playback stopped.");voiceControls();}return;}
  if(!validVoiceSession(state.generation,turn.conversation_id)||turn.status!=="COMPLETED"||
    state.turns.get(turn.id)!==entry||typeof turn.assistant_text!=="string"||!turn.assistant_text.trim())return;
  stopRecognition();stopPlayback();
  const synthesis=window.speechSynthesis,Utterance=window.SpeechSynthesisUtterance;
  if(!synthesis||!Utterance){voiceStatus("Speech playback unavailable. Read the response instead.");voiceControls();return;}
  const locale=/[\u0900-\u097f]/.test(turn.assistant_text)?"hi-IN":voiceLocale($("voice-language").value);
  let voice;
  try{const voices=synthesis.getVoices();voice=pickLocalVoice(voices,locale);
    if(!voice&&voiceState.onlineReplies){
      const lang=locale.toLowerCase();
      voice=voices.find(v=>v&&typeof v.lang==="string"&&v.lang.toLowerCase()===lang)
        ||voices.find(v=>v&&typeof v.lang==="string"&&v.lang.toLowerCase().split("-")[0]===lang.split("-")[0]);
    }
  }catch(_){voiceStatus("Device voice list unavailable. Please try again.");voiceControls();return;}
  if(!voice){voiceStatus("No local "+(locale==="hi-IN"?"Hindi":"English")+" speech voice available. Install an operating-system voice, enable Online voice if you consent, or read the response.");voiceControls();return;}
  const run={epoch:state.generation,cid:turn.conversation_id,button:entry.speechButton,chunks:speechChunks(turn.assistant_text),index:0,timer:null};
  voiceState.playback=run;run.button.textContent="Stop audio";run.button.setAttribute("aria-pressed","true");
  voiceStatus(voice.localService===true?"Reading this response using a local device voice.":"Reading using your consented browser online voice.");voiceControls();
  const active=()=>voiceState.playback===run&&validVoiceSession(run.epoch,run.cid);
  function next(){
    if(!active())return;
    if(run.index>=run.chunks.length){stopPlayback("Playback finished.");voiceState.replyHeard=voiceState.talk;voiceControls();scheduleTalkListen(650);return;}
    let u;
    try{
      u=new Utterance(run.chunks[run.index++]);u.voice=voice;u.lang=voice.lang;u.rate=1;
      u.onend=()=>{if(active()){clearTimeout(run.timer);next();}};
      u.onerror=()=>{if(active()){stopPlayback("Voice playback interrupted. Read the response or retry.");if(voiceState.talk)endTalkMode("Voice playback interrupted. Restart Talk mode when ready.");else voiceControls();}};
      run.timer=setTimeout(()=>{if(active()){stopPlayback("Voice playback timed out.");if(voiceState.talk)endTalkMode("Voice playback timed out. Restart Talk mode when ready.");else voiceControls();}},30000);
      synthesis.speak(u);
    }catch(_){stopPlayback("Speech playback could not start.");if(voiceState.talk)endTalkMode("Speech playback could not start. Restart Talk mode when ready.");else voiceControls();}
  }
  next();
}
function autoSpeakCompletedTurn(turn){
  if(!voiceState.talk)return;
  if(turn.status!=="COMPLETED"){endTalkMode("The AI turn failed. Review the error before continuing Talk mode.");return;}
  voiceState.replyHeard=false;
  const entry=state.turns.get(turn.id);if(entry)speakReply(entry,turn);
  if(!voiceState.playback&&voiceState.talk)endTalkMode("No reply voice is available. Enable Online voice if you consent, or install a device voice, then restart Talk mode.");
}
function attachReplyVoice(entry,turn){
  entry.speechButton.hidden=!(turn.status==="COMPLETED"&&typeof turn.assistant_text==="string"&&turn.assistant_text.trim()&&window.speechSynthesis&&window.SpeechSynthesisUtterance);
  entry.speechButton.onclick=()=>speakReply(entry,turn);
}
$("voice-mic").addEventListener("click",voiceMicClick);
$("voice-talk-mode").addEventListener("change",()=>{
  if($("voice-talk-mode").checked===true)startTalkMode();else endTalkMode();
});
$("voice-online-replies").addEventListener("change",()=>{
  const requested=$("voice-online-replies").checked===true;
  voiceState.onlineReplies=requested&&window.confirm("Your browser may send assistant reply text, including personal information in the reply, to its own online speech service. Enable online speech?");
  $("voice-online-replies").checked=voiceState.onlineReplies;
  if(!voiceState.onlineReplies)stopPlayback();
  voiceControls(state.loading||state.busy||!!state.pending);
});
document.addEventListener("visibilitychange",()=>{
  if(document.hidden)endTalkMode("Talk mode stopped because this tab is hidden.");
});
voiceControls();
// TWIGGY VOICE END

// TWIGGY TALK MODE DISPATCH START
function voiceMayAutoSend(text){
  if(typeof text!=="string")return false;
  const t=text.normalize("NFKC").toLowerCase().trim().replace(/[.!]+$/,"").trim().replace(/\s+/g," ");
  if(!t||t.length>4000)return false;
  // Never dispatch an exact confirmation or likely variation. Includes every
  // server APPROVAL_WORDS phrase; spoken selection is a proposal only.
  if(/^(?:yes|yess|ye|yep|yeah|yse|confirm|approve|sure|ok(?:ay)?|i confirm|i approve|i (?:just )?(?:said|say)|please proceed|go ahead|no|reject|do not proceed|don't proceed|nahi|nahin|haan|han|ha|haa|ji\s+haan)(?:\b|$)/i.test(t))return false;
  if(/^(?:हाँ|हां|जी\s*हाँ|जी\s*हां|ठीक|पुष्टि|मंजूर|ना|नहीं)/u.test(t))return false;
  if(/\b(?:password|passcode|otp|verification code|api key|secret|token)\b|पासवर्ड|ओटीपी/u.test(t))return false;
  return true;
}
function voiceContainsCredential(text){
  return /\b(?:password|passcode|otp|verification code|api key|secret|token)\b|पासवर्ड|ओटीपी/iu.test(text);
}
function voiceMaySendLive(text){
  if(voiceContainsCredential(text))return false;
  if(voiceMayAutoSend(text))return true;
  if(!voiceState.replyHeard)return false;
  const t=text.normalize("NFKC").toLowerCase().trim().replace(/[.!]+$/,"").trim().replace(/\s+/g," ");
  // Only exact spoken phrases after a completed reply has been read aloud.
  // The persisted proposal, expiry, revision, customer and action are checked
  // again by the backend. No approximate speech recognition can approve.
  // Match the server's exact cart-add phrase grammar. This only sends
  // customer text; the backend must still validate the pending action.
  if(/^(?:yes|i said yes)(?:,)? (?:please )?add (?:it|this|this item|that item)(?: to (?:my|the) cart)?(?: please)?$/.test(t))return true;
  return /^(?:i (?:just )?(?:said|say),? yes|yes|yes please|yes, please|yes approve it|yes, approve it|yes approved it|yes, approved it|yes i approve it|yes i approve|yes i confirm|approve it|i approve it|confirm it|yes confirm|yes confirm it|yes, confirm it|confirm this change|yes confirm this change|yes confirm this order|confirm|i confirm|approve|i approve|yes go ahead|yes, go ahead|please proceed|yes add it|yes, add it|yes add this|yes, add this|no|reject|do not proceed|don't proceed|haan|han|ha|haan kar do|haan confirm karo|हाँ|हां|जी हाँ|हाँ कर दो|नहीं|ना|nahi|nahin)$/.test(t);
}
function dispatchSpokenDraft(){
  if(voiceState.talk&&validVoiceSession(state.generation,state.cid)&&voiceMaySendLive($("message-input").value)){
    voiceState.replyHeard=false;
    $("composer").requestSubmit();
  }
}
// TWIGGY TALK MODE DISPATCH END

void restoreBrowserSession();
