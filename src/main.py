import argparse
from simconfig import SimConfig
from data_exporter import DataExporter
from models import ParkingAreaType, VehicleState
import traci
from parking_area import ParkingArea
from vehicle import Vehicle
from vehicle_manager import VehicleManager
from sumo_step_listener import SumoStepListener
from parking_area_manager import ParkingAreaManager
import random
import sumolib
from sumo_helper import SumoHelper


if __name__ == "__main__":
    # Parse Arguments
    parser = argparse.ArgumentParser()
    parser.add_argument("--sumo-mode", help='cli or gui', default="gui")
    parser.add_argument("--sim-config", help='Simulation configuration', default="simconfig.json")
    parser.add_argument("--sumo-config", help='Sumo config file', default="./InTUM/simulation/24h_sim.sumocfg")
    parser.add_argument("--debug", help="set debug mode", default=False)
    parser.add_argument("--debug-vehicle", help="choose vehicle to show debug messages", default=False)
    parser.add_argument("--seed", help="choose vehicle to show debug messages", default=None)
    parser.add_argument("--tag", help="give the simulation a tag", default=None)
    parser.add_argument("--export-altstadt-edges", help="Export Altstadt edges", default=False)
    args = parser.parse_args()

    if args.sumo_mode == "gui":
        sumo_mode = "sumo-gui"
    elif args.sumo_mode =="cli":
        sumo_mode = "sumo"
    else:
        print("Parser: mode not accepted")
        exit()

    # load net file in python for faster routing
    net = sumolib.net.readNet("./InTUM/simulation/ingolstadt_24h.net.xml.gz")

    # load simconfig
    simconfig = SimConfig(path=args.sim_config, debug=bool(args.debug))
    simconfig.load_configuration()
    simconfig.load_allowed_road_types()
    simconfig.load_forbidden_lanes()
    simconfig.load_altstadt_edges()
    simconfig.load_parking_areas()

    # create helper class
    sumo_helper = SumoHelper(net=net)

    # create vehicle_manager
    parking_area_manager = ParkingAreaManager(simconfig=simconfig, sumo_helper=sumo_helper)
    vehicle_manager = VehicleManager(simconfig=simconfig, net=net, parking_area_manager=parking_area_manager, sumo_helper=sumo_helper)
    

    # create exporter
    exporter = DataExporter(simconfig=simconfig, simconfig_file=args.sim_config,
                            vehicle_manager=vehicle_manager, parking_area_manager=parking_area_manager,
                            simulation_tag=args.tag)
    
    print(f"Starting Simulation: {simconfig.get_sim_name()}")

    # run simulation
    if args.seed == None:
        seed = random.randint(0, 2**31 - 1)
    else:
        seed = args.seed

    sumo_cmd = [sumo_mode, "-c", args.sumo_config, 
                    "--delay", "100", "--start",
                    "--begin", str(simconfig.get_sim_start()),
                    "--end", str(simconfig.get_sim_end()),
                    "--no-warnings", "--log", "sumo.log", 
                    "--error-log", "sumo_error.log",
                    "--duration-log.statistics", 
                    "--statistic-output", "stats.xml", 
                    "--output-prefix", f"{exporter.get_export_path()}",  
                    "--summary-output", "summary.xml",
                    "--tripinfo-output", "trips.xml",
                    "--quit-on-end", "--seed", str(seed),
                    "--breakpoints", "43200"]
    traci.start(sumo_cmd)
    traci.addStepListener(SumoStepListener(simconfig=simconfig, vehicle_manager=vehicle_manager, 
                                           parking_area_manager=parking_area_manager, exporter=exporter,
                                           debug_vehicle=args.debug_vehicle,net=net, sumo_helper=sumo_helper))


    # dev
    if args.export_altstadt_edges:
        sumo_helper.find_and_save_altstadt_edges(city_center=simconfig.get_city_center())

    # init parking areas
    parking_area_manager.init_parking_areas()

    while traci.simulation.getTime() < simconfig.get_sim_end(): # pyright: ignore
        traci.simulationStep()

    # end simulation
    traci.close()

    # export metrics
    exporter.export_vehicle_metrics()
    exporter.export_global_metrics()