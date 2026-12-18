from simconfig import SimConfig
import math
from data_exporter import DataExporter
from models import VehicleState, TimeStamps, ParkingAreaType
from vehicle import Vehicle
from vehicle_manager import VehicleManager
from parking_area_manager import ParkingAreaManager
import traci
from sumo_helper import SumoHelper
import zlib
from sumolib.net import Net
import time


class SumoStepListener(traci.StepListener):
    vehicle_manager: VehicleManager
    simconfig: SimConfig
    parking_area_manager: ParkingAreaManager

    def __init__(self, vehicle_manager, simconfig: SimConfig, parking_area_manager, exporter: DataExporter, 
                 debug_vehicle: str, net: Net, sumo_helper:SumoHelper):
        super().__init__()
        self.vehicle_manager = vehicle_manager
        self.sumo_helper = sumo_helper
        self.simconfig = simconfig
        self.parking_area_manager = parking_area_manager
        self.exporter = exporter
        self.debug_vehicle = debug_vehicle
        self.net = net
        self.step_nr = 0
        self.setp_length = 0.25
        self.simstart = 0
        self.skip_steps = 4


    def make_vehicle_go_to_parking_garage(self,vid,vehicle:Vehicle):
        closest_available_parking_area = self.parking_area_manager.find_closest_available_parking_garage(edge=vehicle.get_target_edge())["parking_area"]
        parking_area_edge = closest_available_parking_area.get_edge()

        try:
            traci.vehicle.changeTarget(vehID=vid,edgeID=parking_area_edge)
            new_route = traci.vehicle.getRoute(vehID=vid)
            vehicle.set_route(route=new_route)
            self.vehicle_manager.set_vehicle_state(vid=vid,state=VehicleState.DRIVE_TO_GARAGE)
            traci.vehicle.setColor(vid, (0,200,100,255)) # green    
            vehicle.set_wanted_parking_garage(parking_garage=closest_available_parking_area)
            # remove stops from routing
            for i in reversed(range(len(traci.vehicle.getStops(vid)))):
                traci.vehicle.replaceStop(vid, i, "")
        except:
            print(f"{vid} could not be rerouted, maybe stuck in Parking Garage Entrance")


    def make_vehicle_cruising_to_parking(self, vid, now, vehicle: Vehicle):
        traci.vehicle.setColor(vid, (0,160,255,255)) # cyan
        self.vehicle_manager.set_vehicle_state(vid=vid, state=VehicleState.CRUISING_TO_TARGET)
        vehicle.add_timestamp(key=TimeStamps.START_OF_CRUISING, value=now)
        cruising_abort_timestamp = self.vehicle_manager.calculate_cruising_abort_timestamp(
                                                    now=now,
                                                    target_edge=vehicle.get_target_edge(), 
                                                    duration=vehicle.get_parking_duration())
        vehicle.add_timestamp(key=TimeStamps.ABORT_CRUISING, value=cruising_abort_timestamp)

    # TODO: add traci.stop at the end of the target edge
    def make_new_vehicle(self,vid,current_edge,now):
        # get route informations
        route = traci.vehicle.getRoute(vid)

        # check if vehicle target is in the city
        vehicle_target_edge = route[-1]
        vehicle_target_pos = self.sumo_helper.get_middle_of_edge_position(vehicle_target_edge)
        city_center = self.simconfig.get_city_center()
        if not self.sumo_helper.check_if_edge_in_city(edge=current_edge, city_center=city_center) and self.sumo_helper.check_if_edge_in_city(edge=vehicle_target_edge, city_center=city_center) and "bus" not in vid:
            new_vehicle_state = VehicleState.INCOMING
            
            # regenerate target for vehicle
            from_edge = route[traci.vehicle.getRouteIndex(vid)]
            v_type = traci.vehicle.getTypeID(vid)
            # generate random target
            for _ in range(100):
                random_pos_in_altstadt = self.parking_area_manager.generate_random_target_in_altstadt(
                                                            x=self.simconfig.get_city_center()[0],
                                                            y=self.simconfig.get_city_center()[1],
                                                            radius=self.simconfig.get_city_center_radius())
                closest_edge = self.parking_area_manager.find_closest_edge_to_position(
                                                            x=random_pos_in_altstadt[0],
                                                            y=random_pos_in_altstadt[1],
                                                            edges=self.simconfig.get_altstadt_edges())

                # Ziel unerreichbar -> neuen Punkt würfeln
                if not traci.simulation.findRoute(from_edge, closest_edge, vType=v_type).edges:
                    continue

                traci.vehicle.changeTarget(vehID=vid, edgeID=closest_edge)
                vehicle_target_edge = closest_edge
                vehicle_target_pos = random_pos_in_altstadt
                route = traci.vehicle.getRoute(vid)
                break
            else:
                # nach 100 Versuchen kein erreichbares Ziel gefunden
                print(f"Kein erreichbares Ziel für {vid} gefunden")
        # ignore trips, starting in altstadt or ending outside altstadt
        else:
            new_vehicle_state = VehicleState.IGNORE

        # add vehicle to python
        self.vehicle_manager.add_vehicle(vid=vid,state=new_vehicle_state, now=now,
                                            target_edge=vehicle_target_edge, route=route, target_pos=vehicle_target_pos)


    def make_vehicle_look_for_parking_areas_on_current_edge(self, current_edge,vehicle:Vehicle,vid,vehicle_state,now,current_lane):
        available = self.parking_area_manager.check_edge_for_parking_areas(edge=current_edge)

        # check / analyse all parking opportunities
        for area in available:

            # skip, if duration exceeds on-street
            if (area.get_type() == ParkingAreaType.ON_STREET) and (vehicle.get_parking_duration() > self.simconfig.get_max_on_street_parking_duration()):
                continue

            remaining_distance = self.sumo_helper.get_distance_between_edges(edge1=area.get_edge(), edge2=vehicle.get_target_edge())
            choose_area = self.parking_area_manager.evaluate_parking_area(
                                        parking_area=area,
                                        target_edge=vehicle.get_target_edge(),
                                        duration=vehicle.get_parking_duration(),
                                        costs_closest_garage=vehicle.get_closest_garage_costs())
            # take parking area
            if choose_area:
                traci.vehicle.setRoute(vehID=vid, edgeList=[current_edge])
                #traci.vehicle.highlight(vid, (255,60,0,255))  # red 
                traci.vehicle.highlight(vid, (0,160,255,255))  # cyan

                # try to add a maneuver
                park_in_timestamp = now 
                if area.get_type() == ParkingAreaType.ON_STREET:
                    self.vehicle_manager.set_vehicle_state(vid=vid, state=VehicleState.PARKING_MANEUVER)
                    self.vehicle_manager.add_park_in_maneuver(vid=vid, current_edge=current_edge, current_lane=current_lane)
                    park_in_timestamp = now + self.simconfig.get_park_in_delay_in_seconds() + 1 
                elif area.get_type() == ParkingAreaType.OFF_STREET:
                    self.remove_vehicle_from_sumo(vid=vid)
                    
                release_timestamp =  park_in_timestamp + vehicle.get_parking_duration() * 60
                overall_costs_of_parking_area = self.parking_area_manager.calculate_overall_costs_for_parking_area(parking_area=area, distance=remaining_distance,duration=vehicle.get_parking_duration())
                self.parking_area_manager.park_vehicle(area_id=area.get_area_id(), release_timestamp=release_timestamp)
                self.exporter.finalize_vehicle(vid=vid,now=park_in_timestamp,remaining_distance=remaining_distance,
                                               parking_area_type=area.get_type(), parking_area_overall_costs=overall_costs_of_parking_area,
                                               duration=vehicle.get_parking_duration())
                break

        vehicle.update_edge_status(edge=current_edge) 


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

            # current_edge = traci.lane.getEdgeID(current_lane)
            current_edge = current_lane.rsplit("_", 1)[0]

            # skip connector edges & ignore vehicles which are not on the road
            if current_edge[0] == ":" or current_lane == "":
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

                #TODO: Test!!
                # go to other garage if wanted one is full
                availablility_offset = 3
                if vehicle.get_wanted_parking_garage() and vehicle.get_wanted_parking_garage().get_available() <= availablility_offset:
                    self.make_vehicle_go_to_parking_garage(vid=vid,vehicle=vehicle)

                # abort cruising, if time is exceedet
                elif (vehicle.check_if_timestamp_exists(timestamp=TimeStamps.ABORT_CRUISING) and
                                            vehicle_state != VehicleState.DRIVE_TO_GARAGE and vehicle_state != VehicleState.PARKING_MANEUVER and
                                            self.sumo_helper.check_if_timestamp_is_exceeded(now=now, timestamp=vehicle.get_timestamp(key=TimeStamps.ABORT_CRUISING))):
                    self.make_vehicle_go_to_parking_garage(vid=vid,vehicle=vehicle)

                # go directly to parking garage, if parking duration is to long for on-street
                elif vehicle.get_parking_duration() > self.simconfig.get_max_on_street_parking_duration() and vehicle_state == VehicleState.CRUISING_TO_TARGET:
                    self.make_vehicle_go_to_parking_garage(vid=vid,vehicle=vehicle)

                # generate new routes if current edge is last edge
                elif (route_index >= len(route)-1) and (vehicle_state != VehicleState.PARKING_MANEUVER) and (vehicle_state != VehicleState.DRIVE_TO_GARAGE):
                    self.vehicle_manager.set_vehicle_state(vid=vid, state=VehicleState.ROUTING)

                # set vehicles to cruising_to_target when they get inrange           
                elif (self.sumo_helper.check_if_edge_in_city(edge=current_edge,city_center=self.simconfig.get_city_center())) and (vehicle_state == VehicleState.INCOMING):
                    self.make_vehicle_cruising_to_parking(vehicle=vehicle,vid=vid,now=now)
    
            # create NEW vehicle objects
            else:
                self.make_new_vehicle(now=now,current_edge=current_edge,vid=vid)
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
                self.vehicle_manager.generate_cruising_route(vid=vid, current_edge=current_edge, current_lane=current_lane, now=now)
                self.vehicle_manager.set_vehicle_state(vid=vid,state=VehicleState.CRUISING_FOR_PARKING)      

            # check current edge parking areas
            parking_search_states = [VehicleState.CRUISING_TO_TARGET, VehicleState.CRUISING_FOR_PARKING, VehicleState.DRIVE_TO_GARAGE]
            if vehicle_state in parking_search_states:
                self.make_vehicle_look_for_parking_areas_on_current_edge(vid=vid,current_edge=current_edge,now=now,vehicle=vehicle,vehicle_state=vehicle_state,current_lane=current_lane)
                 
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
                self.remove_vehicle_from_sumo(vid=vid)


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

    def remove_vehicle_from_sumo(self,vid):
        try:
            traci.vehicle.remove(vehID=vid)
        except traci.TraCIException:
            print(f"DEBUG: vehicle {vid} konnte nicht removed werden (schon weg)")