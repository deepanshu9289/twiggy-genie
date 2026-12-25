import asyncio
import time
import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock,patch
from uuid import uuid4

from app.agent_action_policy import normalize_action_proposal
from app.agent_order_cancellation import (
    CancellationPlanner,CancellationPlanningError,CancellationReservation,
    cancellation_definition,cancellation_text,is_cancellation_request,
    validate_cancellation_result,execute_approved_cancellation,try_direct_cancellation,
    reserve_cancellation,
)
from app.agent_approval_service import AgentApprovalConflictError,AgentApprovalError
from app.agent_mcp_client import AgentMCPExecutionError,AgentMCPAuthorizationError,MCPToolDefinition,READ_ONLY_TOOLS
from app.agent_reasoning import run_agent_reasoning,AgentReasoningSecurityError

MODULE="app.agent_order_cancellation."
OID="12345678-1234-1234-1234-123456789abc"
OTHER="22345678-1234-1234-1234-123456789abc"

def tracked(**updates):
    return {"order_id":OID,"order_mode":"simulation","status":"PLACED","can_cancel":True,
            "is_terminal":False,"total_price":100,"currency":"INR","total_items":1,
            "total_quantity":1,"items":[{"dish_name":"Paneer","restaurant_name":"Kitchen",
                                       "quantity":1,"unit_price":100,"line_total":100}],
            "simulation_schedule":{"PREPARING":int(time.time())+60},**updates}

def cancelled(**updates):
    return tracked(status="CANCELLED",can_cancel=False,is_terminal=True,**updates)

def reservation():
    return CancellationReservation("a","u","c","t",
        normalize_action_proposal("cancel_order",{"order_id":OID}),int(time.time())+60)

class TestCancellationValidation(unittest.TestCase):
    def test_definition_only_order_id(self):
        definition=cancellation_definition()
        self.assertEqual(definition.name,"cancel_order")
        self.assertEqual(set(definition.input_schema["properties"]),{"order_id"})
        self.assertFalse(definition.input_schema["additionalProperties"])

    def test_explicit_intent(self):
        for text in ("cancel my order","cancel kar do","ऑर्डर रद्द करो"):
            self.assertTrue(is_cancellation_request(text))

    def test_negation(self):
        for text in ("don't cancel my order","cancel mat karo","कैंसिल मत करो","track my order"):
            self.assertFalse(is_cancellation_request(text))

    def test_proposal_shows_order_and_cutoff(self):
        data=tracked()
        text,deadline=cancellation_text(data,OID)
        self.assertEqual(deadline,data["simulation_schedule"]["PREPARING"])
        self.assertIn(OID,text)
        self.assertIn("Rs. 100",text)
        self.assertIn("No cancellation has been performed",text)

    def test_preparing_cannot_cancel(self):
        with self.assertRaises(CancellationPlanningError):
            cancellation_text(tracked(status="PREPARING",can_cancel=False),OID)

    def test_expired_window(self):
        with self.assertRaises(CancellationPlanningError):
            cancellation_text(tracked(simulation_schedule={"PREPARING":int(time.time())}),OID)

    def test_wrong_order_id(self):
        with self.assertRaises(CancellationPlanningError):
            cancellation_text(tracked(order_id=OTHER),OID)

    def test_verified_cancellation(self):
        data=cancelled()
        self.assertIs(validate_cancellation_result(data,OID),data)

    def test_unverified_cancellation(self):
        with self.assertRaises(CancellationPlanningError):
            validate_cancellation_result(tracked(),OID)


class TestCancellationPlanner(unittest.IsolatedAsyncioTestCase):
    async def test_explicit_id_creates_exact_approval(self):
        order=tracked()
        with patch(MODULE+"get_running_turn",return_value={"user_text":"Cancel "+OID}), \
             patch(MODULE+"execute_conversation_tool",new_callable=AsyncMock,return_value=order) as mcp, \
             patch(MODULE+"create_pending_approval") as save:
            text,reads=await CancellationPlanner({}).propose(NS(),"u","c","t",{"order_id":OID})
        self.assertEqual(reads,1)
        self.assertEqual(mcp.await_args.args[4:],("track_order",{"order_id":OID}))
        self.assertEqual(save.call_args.args[3].arguments,{"order_id":OID})
        self.assertEqual(save.call_args.args[4],text)
        self.assertEqual(save.call_args.kwargs["expires_at"],order["simulation_schedule"]["PREPARING"])
        self.assertNotIn("cart_revision",save.call_args.kwargs)

    async def test_model_cannot_override_explicit_target(self):
        with patch(MODULE+"get_running_turn",return_value={"user_text":"Cancel "+OID}), \
             patch(MODULE+"execute_conversation_tool",new_callable=AsyncMock) as mcp:
            _,reads=await CancellationPlanner({}).propose(NS(),"u","c","t",{"order_id":OTHER})
        self.assertEqual(reads,0)
        mcp.assert_not_awaited()

    async def test_unverified_reference_not_dispatched(self):
        with patch(MODULE+"get_running_turn",return_value={"user_text":"cancel that order"}), \
             patch(MODULE+"recent_placed_ids",return_value=set()), \
             patch(MODULE+"execute_conversation_tool",new_callable=AsyncMock) as mcp:
            _,reads=await CancellationPlanner({}).propose(NS(),"u","c","t",{"order_id":OID})
        self.assertEqual(reads,0)
        mcp.assert_not_awaited()

    async def test_recent_verified_placement(self):
        with patch(MODULE+"get_running_turn",return_value={"user_text":"cancel that order"}), \
             patch(MODULE+"recent_placed_ids",return_value={OID}), \
             patch(MODULE+"execute_conversation_tool",new_callable=AsyncMock,return_value=tracked()), \
             patch(MODULE+"create_pending_approval") as save:
            _,reads=await CancellationPlanner({}).propose(NS(),"u","c","t",{"order_id":OID})
        self.assertEqual(reads,1)
        save.assert_called_once()

    async def test_non_cancellable_never_approved(self):
        with patch(MODULE+"get_running_turn",return_value={"user_text":"cancel "+OID}), \
             patch(MODULE+"execute_conversation_tool",new_callable=AsyncMock,
                   return_value=tracked(status="PREPARING",can_cancel=False)), \
             patch(MODULE+"create_pending_approval") as save:
            answer,_=await CancellationPlanner({}).propose(NS(),"u","c","t",{"order_id":OID})
        self.assertIn("cannot be cancelled",answer)
        save.assert_not_called()

    async def test_direct_exact_request_uses_read_only_session(self):
        @asynccontextmanager
        async def session(**kwargs):
            self.assertIsNone(kwargs["authorization_policy"])
            yield NS(user_id="u")
        with patch(MODULE+"open_agent_mcp_session",new=session), \
             patch.object(CancellationPlanner,"propose",new_callable=AsyncMock,return_value=("proposal",1)) as plan:
            result=await try_direct_cancellation("u","c","t","cancel "+OID)
        self.assertEqual(result,("proposal",1))
        self.assertEqual(plan.await_args.args[-1],{"order_id":OID})


class TestCancellationDispatch(unittest.IsolatedAsyncioTestCase):
    async def dispatch(self,results):
        policies=[]
        @asynccontextmanager
        async def session(**kwargs):
            policies.append(kwargs["authorization_policy"])
            yield NS(user_id="u")
        async def finish(r,status,reason,order=None):
            return {"status":status,"reason":reason,"order":order}
        with patch(MODULE+"reserve_cancellation",return_value=reservation()), \
             patch(MODULE+"open_agent_mcp_session",new=session), \
             patch(MODULE+"execute_conversation_tool",new_callable=AsyncMock,side_effect=results) as mcp, \
             patch(MODULE+"finish_cancellation",side_effect=finish):
            execution=await execute_approved_cancellation("u","c","t","a")
        return execution,mcp,policies[0]

    async def test_exact_cancellation_and_single_use_policy(self):
        result,mcp,policy=await self.dispatch([tracked(),cancelled()])
        self.assertEqual(result["status"],"SUCCEEDED")
        self.assertEqual(mcp.await_args.args[4:],("cancel_order",{"order_id":OID}))
        with self.assertRaises(AgentMCPAuthorizationError):
            policy("cancel_order",{"order_id":OTHER})
        policy("cancel_order",{"order_id":OID})
        with self.assertRaises(AgentMCPAuthorizationError):
            policy("cancel_order",{"order_id":OID})

    async def test_already_cancelled_no_write(self):
        result,mcp,_=await self.dispatch([cancelled()])
        self.assertEqual(result["reason"],"ALREADY_CANCELLED")
        self.assertEqual(mcp.await_count,1)

    async def test_late_cancellation_no_write(self):
        result,mcp,_=await self.dispatch([tracked(status="PREPARING",can_cancel=False)])
        self.assertEqual(result["reason"],"NOT_CANCELLABLE")
        self.assertEqual(mcp.await_count,1)

    async def test_unknown_outcome_no_replay(self):
        result,mcp,_=await self.dispatch([tracked(),AgentMCPExecutionError("Interrupted",outcome_unknown=True)])
        self.assertEqual(result["status"],"UNKNOWN")
        self.assertEqual(mcp.await_count,2)

    async def test_wrong_result_not_reported_success(self):
        result,mcp,_=await self.dispatch([tracked(),tracked()])
        self.assertEqual(result["status"],"UNKNOWN")
        self.assertEqual(mcp.await_count,2)


class TestCancellationReasoning(unittest.IsolatedAsyncioTestCase):
    async def run_loop(self,enabled,name):
        planner=NS(cancellation_enabled=enabled,propose=AsyncMock(return_value=("proposal",1)))
        provider=NS(generate=AsyncMock(return_value=NS(
            usage=NS(input_tokens=1,output_tokens=1,thinking_tokens=0,tool_prompt_tokens=0,total_tokens=2,reported=True),
            model_version="test",function_calls=[NS(name=name,arguments={"order_id":OID})])))
        tools=[MCPToolDefinition(name=n,description=n,input_schema={"type":"object"},
                                 output_schema={"type":"object"}) for n in READ_ONLY_TOOLS]
        result=await run_agent_reasoning(provider,NS(user_id="u"),"u","c","t",
              [{"role":"user","parts":[{"text":"cancel order"}]}],tools,proposal_planner=planner)
        return result,planner

    async def test_model_cancel_is_proposal_only(self):
        with patch("app.agent_reasoning.execute_conversation_tool",new_callable=AsyncMock) as dispatch:
            result,planner=await self.run_loop(True,"cancel_order")
        self.assertEqual(result.assistant_text,"proposal")
        planner.propose.assert_awaited_once()
        dispatch.assert_not_awaited()

    async def test_cancel_unavailable_without_mode(self):
        with self.assertRaises(AgentReasoningSecurityError):
            await self.run_loop(False,"cancel_order")


from test_order_preview import OrderPreviewFixture

class TestActualCancellationAndHighValue(OrderPreviewFixture,unittest.TestCase):
    def setUp(self):
        super().setUp()
        from app.conversation_database import create_conversation_tables
        from app.agent_action_database import create_agent_action_tables
        from app.conversation_service import create_conversation
        create_conversation_tables()
        create_agent_action_tables()
        self.prepare_address()
        self.conversation_id=create_conversation(self.user_id,"Cancellation verification")["id"]

    def begin(self,text):
        from app.conversation_service import begin_turn
        return begin_turn(self.user_id,self.conversation_id,text,str(uuid4()))["turn"]["id"]

    def complete(self,turn,text):
        from app.conversation_service import complete_turn
        complete_turn(self.user_id,self.conversation_id,turn,text,"gemini","test-model")

    def claim(self,turn):
        from app.agent_approval_service import claim_pending_approval
        return claim_pending_approval(self.user_id,self.conversation_id,turn)["claim"]

    def session(self):
        from app.cart_service import view_cart
        from app.order_service import preview_order,place_order
        from app.order_tracking import track_order,cancel_order
        user_id=self.user_id
        @asynccontextmanager
        async def connect(**kwargs):
            policy=kwargs["authorization_policy"]
            class Client:
                async def call_tool(self,name,arguments=None,before_dispatch=None):
                    if policy is not None:
                        policy(name,arguments)
                    elif name not in READ_ONLY_TOOLS:
                        raise AgentMCPAuthorizationError("Read only")
                    await before_dispatch()
                    if name=="view_cart":
                        return view_cart(user_id)
                    if name=="preview_order":
                        return preview_order(user_id)
                    if name=="place_order":
                        return place_order(user_id,arguments["confirmation_id"],arguments["confirm"])
                    if name=="track_order":
                        return track_order(user_id,arguments["order_id"])
                    if name=="cancel_order":
                        return cancel_order(user_id,arguments["order_id"])
                    raise AssertionError("Unexpected tool")
            client=Client()
            client.user_id=user_id
            yield client
        return connect

    def make_order(self):
        from app.cart_service import add_to_cart
        from app.order_service import preview_order,place_order
        add_to_cart(self.user_id,"D1",1)
        preview=preview_order(self.user_id)
        return place_order(self.user_id,preview["confirmation_id"],True)["order_id"]

    def cancellation_proposal(self,order_id):
        turn=self.begin("Cancel "+order_id)
        with patch(MODULE+"open_agent_mcp_session",new=self.session()):
            text,calls=asyncio.run(try_direct_cancellation(self.user_id,self.conversation_id,turn,"Cancel "+order_id))
        self.assertEqual(calls,1)
        self.assertIn("Reply yes",text)
        self.complete(turn,text)

    def test_real_cancel_after_yes_only(self):
        from app.order_tracking import track_order
        now=int(time.time())
        with patch("time.time",return_value=now):
            order_id=self.make_order()
            self.cancellation_proposal(order_id)
            self.assertNotEqual(track_order(self.user_id,order_id)["status"],"CANCELLED")
            turn=self.begin("yes")
            claim=self.claim(turn)
            with patch(MODULE+"open_agent_mcp_session",new=self.session()):
                result=asyncio.run(execute_approved_cancellation(self.user_id,self.conversation_id,turn,claim.approval_id))
            self.assertEqual(result["status"],"SUCCEEDED")
            actual=track_order(self.user_id,order_id)
            self.assertEqual(actual["status"],"CANCELLED")
            self.assertEqual(sum(e["status"]=="CANCELLED" for e in actual["status_history"]),1)
            with self.assertRaises(AgentApprovalConflictError):
                reserve_cancellation(self.user_id,self.conversation_id,turn,claim.approval_id)

    def test_real_expired_cancellation_no_dispatch(self):
        from app.order_tracking import track_order
        from app.agent_approval_service import claim_pending_approval
        now=int(time.time())
        with patch("time.time",return_value=now):
            order_id=self.make_order()
            self.cancellation_proposal(order_id)
            cutoff=track_order(self.user_id,order_id)["simulation_schedule"]["PREPARING"]
        with patch("time.time",return_value=cutoff+1):
            turn=self.begin("yes")
            result=claim_pending_approval(self.user_id,self.conversation_id,turn)
            self.assertEqual(result["status"],"EXPIRED")
            self.assertNotEqual(track_order(self.user_id,order_id)["status"],"CANCELLED")

    def order_preview(self,quantity):
        from app.profile_service import update_customer_profile_partial
        from app.cart_service import add_to_cart
        from app.agent_order_planning import prepare_order_preview
        update_customer_profile_partial(self.user_id,{"preferred_budget":5000})
        add_to_cart(self.user_id,"D1",quantity)
        turn=self.begin("Checkout")
        with patch("app.agent_order_planning.open_agent_mcp_session",new=self.session()):
            text,calls=asyncio.run(prepare_order_preview(self.user_id,self.conversation_id,turn,{}))
        self.assertEqual(calls,1)
        self.complete(turn,text)
        return text

    def approve_order(self):
        from app.agent_order_planning import handle_approved_order
        turn=self.begin("yes")
        claim=self.claim(turn)
        with patch("app.agent_order_execution.open_agent_mcp_session",new=self.session()):
            text=asyncio.run(handle_approved_order(self.user_id,self.conversation_id,turn,claim))
        return turn,claim,text

    def test_exactly_2000_requires_one_confirmation(self):
        from app.order_tracking import get_order_history
        with patch("time.time",return_value=int(time.time())):
            text=self.order_preview(20)
            self.assertIn("Rs. 2000",text)
            self.assertNotIn("another explicit confirmation",text)
            _,claim,result=self.approve_order()
            self.assertEqual(claim.approval_kind,"ORDER")
            self.assertIn("placed successfully",result)
            self.assertEqual(get_order_history(self.user_id)["total_orders"],1)

    def test_reject_high_value_second_confirmation(self):
        from app.agent_cart_planning import run_commerce_agent
        from app.cart_service import view_cart
        from app.order_tracking import get_order_history
        with patch("time.time",return_value=int(time.time())):
            self.order_preview(21)
            turn,claim,text=self.approve_order()
            self.assertIn("Second confirmation required",text)
            self.complete(turn,text)
            reject=self.begin("no")
            with patch("app.agent_order_planning.execute_approved_order_action",new_callable=AsyncMock) as dispatch:
                result=asyncio.run(run_commerce_agent(self.user_id,self.conversation_id,reject,[]))
            self.assertIn("rejected",result.assistant_text)
            dispatch.assert_not_awaited()
            self.assertFalse(view_cart(self.user_id)["is_empty"])
            self.assertEqual(get_order_history(self.user_id)["total_orders"],0)


if __name__=="__main__":
    unittest.main(verbosity=2)
