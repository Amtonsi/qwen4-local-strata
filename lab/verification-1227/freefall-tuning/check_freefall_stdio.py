from serve.freefall_tools import FreefallTools
import json
session=FreefallTools()
try:
    tools=session.rpc("tools/list",{})["tools"]
    tool=next(item for item in tools if item["name"]=="freefall_tasks")
    print(len(tools),"tools")
    result=session.rpc("tools/call",{"name":"freefall_tasks","arguments":{}})
    print("freefall_tasks", "isError",result.get("isError",False),"content",len(result.get("content",[])))
    if result.get("isError"):print(str(result)[:380])
    assert not result.get("isError") and isinstance(result.get("content"),list)
finally:
    session.close()
