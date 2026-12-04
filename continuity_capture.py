"""Host-only capture of real user input and completed agent answers.

No model tool receives write access. The host must enable capture explicitly.
A reused turn ID is never replayed automatically.
"""
from uuid import uuid4
from episode_store import _identifier

class CaptureSession:
    def __init__(self,store,namespace,agent,conversation_id=None):
        self.store=store
        self.namespace=namespace
        self.conversation_id=conversation_id if conversation_id is not None else uuid4().hex
        store._scope(namespace,self.conversation_id,required=True)
        self.agent=agent
        self.management=None

    def respond(self,prompt,*,turn_id=None):
        turn=uuid4().hex if turn_id is None else _identifier(turn_id,"turn_id",180)
        user_id=turn+":user"
        assistant_id=turn+":assistant"
        # Atomic record detects a reused ID, including concurrent retries.
        recorded=self.store.record(self.namespace,self.conversation_id,
            [{"message_id":user_id,"role":"user","content":prompt}])
        if recorded["messages"][0]["status"]!="stored":
            raise ValueError("Turn already recorded; inspect history before retrying")
        if self.management is not None:self.management.begin(turn,prompt)
        try:
            answer=self.agent.run(prompt)
        finally:
            if self.management is not None:self.management.end()
        # Only the actual returned final answer is stored, not tool traces or
        # synthetic runtime messages. If the model fails, the input remains.
        try:
            self.store.record(self.namespace,self.conversation_id,
                [{"message_id":assistant_id,"role":"assistant","content":answer}])
        except Exception as exc:
            return {"status":"answer_not_recorded","answer":answer,"turn_id":turn,
                    "error":type(exc).__name__+": "+str(exc)}
        return {"status":"stored","answer":answer,"turn_id":turn}
