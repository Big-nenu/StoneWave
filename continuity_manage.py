"""Host-authorized explicit memory tools. Model requests are never authority."""
import hashlib
import json
from episode_explicit import ExplicitMemory, MAX_QUOTE

class MemoryManagement:
    def __init__(self,store,namespace,conversation_id,confirm):
        self.store=store
        self.namespace=namespace
        self.conversation_id=conversation_id
        store._scope(namespace,conversation_id,required=True)
        self.memory=ExplicitMemory(store)
        self.confirm=confirm
        self._current=None
        self._attempts={}

    def begin(self,turn,prompt):
        if self._current is not None:raise RuntimeError("Memory turn already active")
        self._current=(turn,prompt)
        self._attempts={}

    def end(self):
        self._current=None
        self._attempts={}

    def _execute(self,action,quote=None,entry_id=None):
        if self._current is None:raise PermissionError("No captured user turn")
        turn,prompt=self._current
        if action in ("save","replace"):
            if not isinstance(quote,str) or not quote.strip() or len(quote)>MAX_QUOTE or quote not in prompt:
                raise ValueError("Quote must be an exact excerpt of the current user message")
        if action in ("replace","retire") and (type(entry_id) is not int or entry_id<=0):
            raise ValueError("Invalid entry ID")
        key=(action,quote,entry_id)
        if key in self._attempts:
            previous=self._attempts[key]
            if previous is None:raise PermissionError("Previous request not approved or outcome uncertain")
            return previous
        if len(self._attempts)>=3:raise PermissionError("Maximum three distinct memory proposals per turn")
        old=self.memory.read(self.namespace,entry_id) if entry_id is not None else None
        if entry_id is not None and (old is None or not old["active"]):
            raise ValueError("Target must be active in this project")
        proposal={"action":action,"namespace":self.namespace,"old":old["text"] if old else None,"new":quote,"entry_id":entry_id}
        self._attempts[key]=None
        if self.confirm(proposal) is not True:
            raise PermissionError("User did not authorize the memory action")
        if action=="retire":
            result=self.memory.retire(self.namespace,entry_id)
        else:
            # Stable request key scoped to the captured turn and exact proposal.
            digest=hashlib.sha256(json.dumps([self.conversation_id,turn,*key],ensure_ascii=False).encode()).hexdigest()
            result=self.memory.save(self.namespace,self.conversation_id,turn+":user",quote,"host:"+digest,replaces_id=entry_id)
        self._attempts[key]=result
        return result

    def register(self,registry):
        @registry.register(effect="write")
        def remember_explicit(quote:str):
            """Request saving an exact excerpt of the current user message; requires separate host confirmation. Use only for an explicit request to remember. Do not claim success unless stored."""
            return self._execute("save",quote)
        @registry.register(effect="write")
        def replace_explicit(entry_id:int,quote:str):
            """Request replacing a known active explicit memory ID with an exact excerpt of the current user message. Requires host confirmation."""
            return self._execute("replace",quote,entry_id)
        @registry.register(effect="write")
        def retire_explicit(entry_id:int):
            """Request retiring a known active explicit memory ID, preserving history; requires host confirmation. Does not erase original messages."""
            return self._execute("retire",entry_id=entry_id)

def terminal_confirm(proposal,ask=input,show=print):
    # JSON escaping prevents terminal control sequences in model/user text.
    show("Confirm explicit memory action: "+json.dumps(proposal,ensure_ascii=True),flush=True)
    try:return ask("Authorize this exact action? [y/N]: ").strip().lower()=="y"
    except (EOFError,KeyboardInterrupt):return False
