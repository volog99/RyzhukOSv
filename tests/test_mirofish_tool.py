from ryzhuk_os.mirofish_tool import MiroFishConfig, MiroFishError, MiroFishTool


def test_config_reads_environment_and_bounds_rounds():
    config = MiroFishConfig.from_environment(
        {
            "MIROFISH_BASE_URL": "http://mirofish:5001/",
            "MIROFISH_API_KEY": "key",
            "RYZHUK_MIROFISH_MAX_ROUNDS": "25",
        }
    )
    assert config.base_url == "http://mirofish:5001"
    assert config.api_key == "key"
    assert config.max_rounds == 25


def test_create_simulation_maps_response():
    tool = MiroFishTool(MiroFishConfig(base_url="http://test"))
    tool._post = lambda path, payload: {
        "success": True,
        "data": {
            "simulation_id": "sim_1",
            "project_id": "proj_1",
            "graph_id": "graph_1",
            "status": "created",
        },
    }
    result = tool.create_simulation(project_id="proj_1", graph_id="graph_1")
    assert result.simulation_id == "sim_1"
    assert result.graph_id == "graph_1"


def test_start_simulation_enforces_round_budget():
    tool = MiroFishTool(MiroFishConfig(max_rounds=10))
    try:
        tool.start_simulation(simulation_id="sim_1", max_rounds=11)
    except ValueError as error:
        assert "between 1 and 10" in str(error)
    else:
        raise AssertionError("round budget must be enforced")


def test_failed_response_is_not_silently_accepted():
    tool = MiroFishTool(MiroFishConfig())
    tool._post = lambda path, payload: {"success": False, "error": "not ready"}
    try:
        tool.create_simulation(project_id="p", graph_id="g")
    except MiroFishError as error:
        assert "not ready" in str(error)
    else:
        raise AssertionError("failed MiroFish response must raise")
