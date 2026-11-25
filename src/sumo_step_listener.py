from simconfig import SimConfig
import math
from data_exporter import DataExporter
from models import ParkingAreaType, VehicleState, TimeStamps
from parking_area import ParkingArea
from vehicle import Vehicle, ObservedEdge
from vehicle_manager import VehicleManager
from parking_area_manager import ParkingAreaManager
from parking_area_utility_calculator import ParkingAreaCostCalculator
import traci
from datetime import datetime
import helper
import zlib
import sumolib
import json
from sumolib.net import Net


class SumoStepListener(traci.StepListener):
    vehicle_manager: VehicleManager
    simconfig: SimConfig
    parking_area_manager: ParkingAreaManager
    cost_calculator: ParkingAreaCostCalculator

    def __init__(self, vehicle_manager, simconfig: SimConfig, parking_area_manager, exporter: DataExporter, 
                 debug_vehicle: str, net: Net):
        super().__init__()
        self.vehicle_manager = vehicle_manager
        self.simconfig = simconfig
        self.parking_area_manager = parking_area_manager
        self.exporter = exporter
        self.debug_vehicle = debug_vehicle
        self.cost_calculator = ParkingAreaCostCalculator(simconfig=self.simconfig)
        self.net = net
        self.step_nr = 0
        self.setp_length = 0.25
        self.simstart = 0

        # configure
        self.skip_steps = 4

    # do a step in simulation
    def step(self, t):
        if self.simstart == 0:
            self.simstart = traci.simulation.getTime()
            now = self.simstart
        else:
            now = self.simstart + self.step_nr * self.setp_length

        self.step_nr += 1

        # get  vehicle id
        for vid in traci.vehicle.getIDList():
            # process cars only all k steps
            if (zlib.crc32(vid.encode()) + self.step_nr) % self.skip_steps != 0:
                continue

            # get vehicle and position
            vehicle = self.vehicle_manager.get_vehicle_by_id(vid)
            current_lane = traci.vehicle.getLaneID(vid)
            # ignore vehicles which are not on the road
            if current_lane == "":
                continue
            # current_edge = traci.lane.getEdgeID(current_lane)
            current_edge = current_lane.rsplit("_", 1)[0]

            # skip connector edges
            if current_edge[0] == ":":
                continue

            # ------------------------------------------------------------------------------------------
            # do state transitions
            # ------------------------------------------------------------------------------------------
            if vehicle != None:
                vehicle_state = vehicle.get_state()

                # ignore vehicle outside city
                if vehicle_state == VehicleState.IGNORE:
                    continue

                # get route informations
                route = vehicle.get_route()
                route_index = route.index(current_edge)
                                
                remaining_distance = vehicle.get_distance_to_target_edge(edge=current_edge)

                # generate new routes if current edge is last edge
                if (route_index >= len(route)-1) and (vehicle_state != VehicleState.PARKING_MANEUVER):
                    self.vehicle_manager.set_vehicle_state(vid=vid, state=VehicleState.ROUTING)

                # set vehicles to observating when they get inrange           
                elif (remaining_distance <= vehicle.get_search_radius()) and (vehicle_state == VehicleState.INCOMING):
                    traci.vehicle.setColor(vid, (0,160,255,255)) # blue
                    self.vehicle_manager.set_vehicle_state(vid=vid, state=VehicleState.CRUISING_TO_TARGET)
                    vehicle.add_timestamp(key=TimeStamps.START_OF_CRUISING, value=now)
    
            # create vehicle objects       
            # TODO: add traci.stop at the end of the target edge
            else:
                # get route informations
                route = traci.vehicle.getRoute(vid)
                route_index = traci.vehicle.getRouteIndex(vid)

                # check if vehicle target is in the city
                vehicle_targe_edge = route[-1]
                vehicle_target_pos = helper.get_middle_of_edge_position(vehicle_targe_edge)
                city_center = self.simconfig.get_city_center()
                if not helper.check_if_edge_in_city(edge=current_edge, city_center=city_center) and helper.check_if_edge_in_city(edge=vehicle_targe_edge, city_center=city_center) and "bus" not in vid:
                    new_vehicle_state = VehicleState.INCOMING
                    # regenerate target for vehicle
                    while True:                        
                        random_pos_in_altstadt = self.parking_area_manager.generate_random_target_in_altstadt(x=self.simconfig.get_city_center()[0],
                                                    y=self.simconfig.get_city_center()[1], radius=self.simconfig.get_search_radius())
                        closest_edge = self.parking_area_manager.find_closest_edge_to_position(x=random_pos_in_altstadt[0],
                                                    y=random_pos_in_altstadt[1], edges=self.simconfig.get_altstadt_edges())
                        try:
                            traci.vehicle.changeTarget(vehID=vid, edgeID=closest_edge)
                        except:
                            continue
                        vehicle_targe_edge = closest_edge
                        vehicle_target_pos = random_pos_in_altstadt
                        route = traci.vehicle.getRoute(vid)
                        break
                # ignore trips, starting in altstadt or ending outside altstadt
                else:
                    new_vehicle_state = VehicleState.IGNORE

                # add vehicle to python
                self.vehicle_manager.add_vehicle(vid=vid,state=new_vehicle_state, 
                                                    target_edge=vehicle_targe_edge, route=route, target_pos=vehicle_target_pos)
                new_vehicle = self.vehicle_manager.get_vehicle_by_id(vid=vid)
                new_vehicle.add_timestamp(key=TimeStamps.START_OF_TRAVEL, value=now)

                # print target dot and search radius of vehicle
                if self.simconfig.get_debug_mode() and new_vehicle_state != VehicleState.IGNORE:
                    new_vehicle.add_vehicle_marker()

                continue

            # ------------------------------------------------------------------------------------------
            # handle vehicle states
            # ------------------------------------------------------------------------------------------
            vehicle_state = vehicle.get_state()

            # ignore connector edges
            if current_edge[0] == ":":
                        continue

            # check edge only once (step listener is checking edge n times) 
            # but check same edge if vehicle is in parking maneuver
            # thats why below if-statements are used instead of elif
            if (not vehicle.is_on_new_edge(current_edge)) and (vehicle_state != VehicleState.PARKING_MANEUVER):
                continue

            # generate new section for cruising    
            if vehicle_state == VehicleState.ROUTING:
                self.vehicle_manager.generate_cruising_route(vid=vid, 
                                                            current_edge=current_edge, 
                                                            current_lane=current_lane, now=now)
                
                self.vehicle_manager.set_vehicle_state(vid=vid,state=VehicleState.CRUISING_FOR_PARKING)      
                #traci.vehicle.highlight(vid, (100,255,0,255)) # green    

            # check parking areas
            if (vehicle_state == VehicleState.CRUISING_TO_TARGET) or (vehicle_state == VehicleState.CRUISING_FOR_PARKING):
                available = self.parking_area_manager.check_edge_for_parking_areas(edge=current_edge)

                # no parking areas on current edge or outside radius
                if (len(available) == 0) or (remaining_distance > vehicle.get_search_radius()):
                    # TODO: ovserved edge removen, ist outside radius
                    new_observed_edge = ObservedEdge(edge=current_edge, available=0)
                    vehicle.add_observed_edge(new_observed_edge)

                # check / analyse all parking opportunities
                for area in available:
                    price_observations= vehicle.get_price_observations()
                    distance_observations = vehicle.get_distance_observations()

                    remaining_distance = helper.get_distance_between_edges(edge1=area.get_edge(), edge2=vehicle.get_target_edge())

                    # vehicle debugging
                    if self.debug_vehicle != None and self.debug_vehicle == vid:
                        print(f"\n---\narea option {area.get_edge()} evaluate {remaining_distance}m/{area.get_costs()}€")
                        print(f"vid {vehicle.get_vehicle_id()} observation average {vehicle.get_distance_average()}m/{vehicle.get_price_average()}€")
                        print(f"full observations {vehicle.get_observation_count()}c/{vehicle.get_distance_observations()}/{vehicle.get_price_observations()}")

                    choose_area = self.cost_calculator.evaluate_parking_area(distance_obervations=distance_observations, 
                                    price_obersvations=price_observations, parking_area_price=area.get_costs(),
                                    parking_area_distance=remaining_distance, scoutings=vehicle.get_observation_count(),
                                    observation_length=vehicle.get_observation_length(), distance_to_target=remaining_distance,
                                    vehicle_state=vehicle_state)
                    
                    # take parking area
                    if choose_area:
                        # vehicle debugging
                        if self.debug_vehicle != None and self.debug_vehicle == vid:
                            print(f"vid {vid} takes parking area {area.get_area_id()}")

                        self.vehicle_manager.set_vehicle_state(vid=vid, state=VehicleState.PARKING_MANEUVER)
                        traci.vehicle.setColor(vid, (255,60,0,255))  # red 

                        # try to add a maneuver
                        self.vehicle_manager.add_park_in_maneuver(vid=vid, current_edge=current_edge, current_lane=current_lane)
                        # TODO: wenn er parkplatz nicht bekommt, weil zu schnell, kann man auch zurück in die suche gehen
                        park_in_timestamp = now + self.simconfig.get_park_in_delay_in_seconds() + 1 
                        release_timestamp =  park_in_timestamp + vehicle.get_parking_duration() * 60
                        self.parking_area_manager.park_vehicle(area_id=area.get_area_id(), release_timestamp=release_timestamp)
                        self.exporter.finalize_vehicle(vid=vid,now=park_in_timestamp,remaining_distance=remaining_distance)
                        break

                    # dont take parking area
                    else:
                        # vehicle debugging
                        if self.debug_vehicle != None and self.debug_vehicle == vid:
                            print(f"vid {vid} dont takes parking area {area.get_area_id()}")

                        price_observations = []
                        distance_observations = []

                        occupacity = area.get_available()
                        target_edge = vehicle.get_target_edge()
                        distance = helper.get_distance_between_edges(edge1=current_edge, edge2=target_edge)
                        price = area.get_costs()
            
                        vehicle.add_observations(distances=[distance], prices=[price])
                        new_observed_edge = ObservedEdge(edge=current_edge, available=occupacity)
                        vehicle.add_observed_edge(new_observed_edge)

                vehicle.update_edge_status(edge=current_edge)  

            # only visualisation and traffic jam effect
            elif vehicle_state == VehicleState.PARKING_MANEUVER:
                stop_state = traci.vehicle.getStopState(vehID=vid)

                # vehicle still driving towards parking stop (bit 0 = stopped)
                if not stop_state & 1:
                    continue

                # vehicle stopped, park-in maneuver takes park_in_delay seconds
                park_in_done_timestamp = vehicle.get_park_in_done_timestamp()
                if park_in_done_timestamp is None:
                    park_in_done_timestamp = now + self.simconfig.get_park_in_delay_in_seconds()
                    vehicle.set_park_in_done_timestamp(timestamp=park_in_done_timestamp)

                # currently parking in
                if now + 1 < park_in_done_timestamp:
                    continue

                # park-in done: remove vehicle before stop ends 
                try:
                    traci.vehicle.remove(vehID=vid)
                except traci.TraCIException:
                    print(f"DEBUG: vehicle {vid} konnte nicht removed werden (schon weg)")


        # clear parking areas
        if now % 60 == 0:
            self.parking_area_manager.clear_parking_areas(time_now=now)

        # add global metrics
        if now % self.simconfig.get_update_interval() == 0:
            self.exporter.add_global_metric(timestamp=now)
            self.exporter.export_global_metrics()
            self.exporter.export_vehicle_metrics()

            sim_duration = self.simconfig.get_sim_end() - self.simconfig.get_sim_start()
            sim_done = now - self.simconfig.get_sim_start()
            progress = math.ceil(sim_done / sim_duration * 100)
            print(f"\rSimulation-Progress: {progress}%   ", end="")

            # export current stats
            self.exporter.export_live_metrics(progress=progress)

            # clear overseen vehicles
            self.vehicle_manager.clear_unremoved_vehicles()

        return True