from simconfig import SimConfig
from models import VehicleState, TimeStamps
from vehicle import Vehicle
import traci
import math
import random
import helper
import sumolib
from sumolib.net import Net
from parking_area_manager import ParkingAreaManager

class VehicleManager():
    def __init__(self, simconfig, net: Net, parking_area_manager: ParkingAreaManager):
        self.simconfig: SimConfig = simconfig
        self.vehicle_list: list[Vehicle] = []
        self.vehicles_added_in_current_interval = 0
        self.net = net
        self.parking_area_manager = parking_area_manager

        parking_duration_ranges = self.simconfig.get_parking_durations()
        # "0-60" -> (0, 60)
        self.parking_intervals = [tuple(map(int, key.split("-"))) for key in parking_duration_ranges]
        self.parking_weights = list(parking_duration_ranges.values())

    def generate_parking_duration(self):
        # choose interval
        lower_bound, upper_bound = random.choices(self.parking_intervals, weights=self.parking_weights, k=1)[0]
        # choose value inside interval
        duration = int(random.uniform(lower_bound, upper_bound))
        return duration


    def calculate_cruising_abort_timestamp(self,  now, duration, target_edge):
        # parking costs
        duration_full_half_hours = math.ceil(duration / 30)
        cost_savings = round(duration_full_half_hours * (self.simconfig.get_off_street_parking_costs() - self.simconfig.get_on_street_parking_costs()),2)

        # walking costs
        closest_parking_garage_pid = self.parking_area_manager.find_closest_available_parking_garage(edge=target_edge)["parking_area"].get_name()
        closest_parking_garage = round(self.parking_area_manager.find_closest_available_parking_garage(edge=target_edge)["distance"] / 1000,3)
        walking_costs = round(2 * (closest_parking_garage - self.simconfig.get_average_parking_area_distance()) / self.simconfig.get_walking_speed(),2)

        # petrol costs
        petrol_costs_per_hour = self.simconfig.get_petrol_consumption_per_hour_in_liters() * self.simconfig.get_petrol_cost_in_euro_per_liter()

        # personal
        persons_in_car = self.simconfig.get_average_persons_in_vehicles()
        cost_of_person = self.simconfig.get_cost_of_a_person()

        # total costs
        time_worth_cruising = round((cost_savings + persons_in_car * cost_of_person * walking_costs) / (petrol_costs_per_hour + persons_in_car * cost_of_person) * 60,1)
        abort_timestamp = now + time_worth_cruising * 60

        print(f"target_edge {target_edge} next garage in {closest_parking_garage} m ({closest_parking_garage_pid}) time worth cruising = {time_worth_cruising}")
        
        return round(abort_timestamp,1)


    def add_vehicle(self, vid, target_edge, state, route, target_pos, now):
        if any(v.get_vehicle_id() == vid for v in self.vehicle_list):
            return(False)

        parking_duration = self.generate_parking_duration()

        new_vehicle = Vehicle(
            vid=vid,
            distance_expectation=self.simconfig.get_distance_expectation(),
            search_radius=self.simconfig.get_search_radius(),
            price_expectation=self.simconfig.get_price_expectation(),
            state=state,
            target_edge=target_edge,
            observation_window_size=self.simconfig.get_observation_window_size(),
            parking_duration=parking_duration,
            target_pos=target_pos
        )
        new_vehicle.set_route(route=route)
        new_vehicle.add_timestamp(key=TimeStamps.START_OF_TRAVEL, value=now)
        
        self.vehicle_list.append(new_vehicle)
        self.vehicles_added_in_current_interval +=1
        return(True)



# local_option = {"edge": available_edge,
#     "lane": available_lane,
#     "angle_to_new_edge": round(angle_to_new_edge / 45) * 45,
#     "angle_to_target": round(angle_to_target / 45) * 45,
#     "direction_of_new_edge": helper.angle_to_direction(angle_to_new_edge),
#     "direction_of_target": helper.angle_to_direction(angle_to_target),
#     "repeatings": edge_repeatings,
#     "seed": random.randint(1, 100)}

    def find_best_local_option(self, local_options):
        turn_penalties = {"F": 0, "R": 0.25, "L": 0.75, "B": 1}

        best_option = None
        best_value = None

        for local_option in local_options:
            new_direction = local_option["direction_of_new_edge"]

            # malus abbiegen
            turn_penalty = turn_penalties[new_direction]

            # malus besuchte Kanten
            visited_penalty = local_option["repeatings"]

            # bonus richtung des Ziels
            target_direction = local_option["direction_of_target"]

            if new_direction == target_direction:
                turn_bonus = 1
            elif target_direction == "B" and new_direction in ("R", "L"):
                turn_bonus = 1 #0.5
            else:
                turn_bonus = 0

            local_option_value = turn_bonus - turn_penalty - visited_penalty

            if best_value is None or local_option_value > best_value:
                best_value = local_option_value
                best_option = local_option

            #print(f"local option {local_option} hat value {local_option_value}")

        return best_option    
            


    def generate_cruising_route(self, vid, current_edge, current_lane, now):
        forbidden_lanes = self.simconfig.get_forbidden_lanes()

        # first entry of new route is current edge with current lane
        new_route = [(current_edge, current_lane)]
        vehicle = self.get_vehicle_by_id(vid=vid)
        vehicle_target_pos = vehicle.get_target_position()

        # variable is used to iterate trought the planing
        used_edge = current_edge
        routing_recursion_depth = self.simconfig.get_routing_lookahead_depth()
        edges_planed = 0

        # plan as much edges as set in the config
        while edges_planed < routing_recursion_depth:
            # find next junction
            junction_pos = self.net.getEdge(used_edge).getToNode().getCoord()

            # calculate the direction of the target from the next junction
            target_vektor = helper.get_vektor_of_two_points(junction_pos, vehicle_target_pos)

            # check amount of lanes on current edge which are usable (to find all connections from all lanes later)
            lane_count = self.net.getEdge(used_edge).getLaneNumber()
            lanes_available = []
            for lane_number in range(0, lane_count):
                lane_name = used_edge + "_" + str(lane_number)
                # find usable edges, if lane count = 1, car needs possibility to continue
                if (self.net.getLane(lane_name).allows("passenger") and lane_name not in forbidden_lanes) or lane_count == 1:
                    lanes_available.append(lane_name)
            amount_of_usable_lanes = len(lanes_available)

            # find all links (following lanes)
            lane_links = []
            for lane_link_runner in lanes_available:
                # transform sumolib lane object to lane names in a list
                outgoing_lanes = []
                for c in self.net.getLane(lane_link_runner).getOutgoing():
                    outgoing_lanes.append(c.getToLane().getID())

                # check connected edges
                for next_lane in outgoing_lanes:
                    #print(f"vid {vid} lane {lane_name} has follower lane {next_lane}")
                    if next_lane not in forbidden_lanes:
                        #print(f"-> vid {vid} allowed to take lane {next_lane}")
                        lane_links.append(next_lane)

            # now find all allowed options from the lane links, which are available
            local_options = []
            for available_links in lane_links:
                available_lane = available_links

                # check if vehicle is allowed
                #if "passenger" not in traci.lane.getAllowed(laneID=available_lane):
                if not self.net.getLane(available_lane).allows("passenger"):
                    continue

                # get edge    
                #available_edge = traci.lane.getEdgeID(laneID=available_lane)
                available_edge = self.net.getLane(available_lane).getEdge().getID()

                # exclude roads verbieten
                allowed_road_types = self.simconfig.get_allowed_road_types()
                edge_types = self.net.getEdge(available_edge).getType().split("|")
                if not helper.check_if_edge_is_car_friendly(allowed_road_types=allowed_road_types, edge_types=edge_types):
                    continue

                # calculate vector of edge
                current_edge_vektor = helper.get_edge_vektor(used_edge)
                new_edge_vektor = helper.get_edge_vektor(available_edge)
                angle_to_new_edge = helper.calc_crossproduct(current_edge_vektor, new_edge_vektor)
                #print(f"angle to new edge {angle_to_new_edge}")
                angle_to_target = helper.calc_crossproduct(current_edge_vektor, target_vektor)
                #print(f"angle to target {angle_to_target}")

                edge_repeatings = vehicle.get_edge_repeatings(available_edge)

                local_option = {"edge": available_edge,
                                "lane": available_lane,
                                "angle_to_new_edge": round(angle_to_new_edge / 45) * 45,
                                "angle_to_target": round(angle_to_target / 45) * 45,
                                "direction_of_new_edge": helper.angle_to_direction(angle_to_new_edge),
                                "direction_of_target": helper.angle_to_direction(angle_to_target),
                                "repeatings": edge_repeatings,
                                "seed": random.randint(1, 100)}
                local_options.append(local_option)
            
            #distance_to_target = traci.simulation.getDistance2D(x1=vehicle_target_pos[0], y1=vehicle_target_pos[1],
            #                                                    x2=junction_pos[0], y2=junction_pos[1], isDriving=False)

            distance_to_target = math.dist(vehicle_target_pos, junction_pos)
            
            if len(local_options) == 0:
                print(f"no cruising options for vid {vid}")
                break

            # find best option
            best_option = self.find_best_local_option(local_options=local_options)

            # append new edge
            new_edge = best_option["edge"]
            new_lane = best_option["lane"]
            new_route.append((new_edge, new_lane))
            vehicle.add_visited_edge(new_edge)
            edges_planed += 1
            used_edge = new_edge

            # prevent short last edge
            #edge_length = traci.lane.getLength(new_route[-1][0] + "_" + new_route[-1][1][-1])
            edge_length = self.net.getLane(new_route[-1][0] + "_" + new_route[-1][1][-1]).getLength()
            if (len(new_route) >= routing_recursion_depth) and (edge_length < 20):
                routing_recursion_depth +=1

            # prevent end on higway
            elif amount_of_usable_lanes > 1:
                routing_recursion_depth +=1
    
        # apply new route
        new_route_only_edges = [e[0] for e in new_route]

        traci.vehicle.setRoute(vehID=vid, edgeList=new_route_only_edges)
        vehicle.set_route(route=new_route_only_edges)
        vehicle.update_sumo_parameters(now=now)
        edge_length = traci.lane.getLength(new_route[-1][1])

        # set stop markers at the end of the edge
        stops = list(traci.vehicle.getStops(vehID=vid))
        try:
            if len(stops) >= 1:
                traci.vehicle.replaceStop(nextStopIndex=0, edgeID=new_route[-1][0], duration=7, vehID=vid, laneIndex=new_route[-1][1][-1], pos=int(edge_length*0.9))
            else:
                traci.vehicle.setStop(edgeID=new_route[-1][0], duration=0, vehID=vid, laneIndex=new_route[-1][1][-1], pos=int(edge_length*0.9))
        except traci.exceptions.TraCIException as e:
            pass
            
        # reapply route to prevent rerouting by stops
        traci.vehicle.setRoute(vehID=vid, edgeList=new_route_only_edges)


    def add_park_in_maneuver(self, vid, current_edge, current_lane):
        # generate a valid parking stop
        edge_length = traci.lane.getLength(laneID=current_lane)
        duration = self.simconfig.get_park_in_delay_in_seconds() + 1
        min_edge_position = 30
        #TODO: needs testing 
        while True:    
            if edge_length < min_edge_position:
                parking_position = int(edge_length)
            else:
                parking_position = int(edge_length * (random.randint(min_edge_position, 100) / 100))
            traci.vehicle.setRoute(vehID=vid, edgeList=[(current_edge)])
            try:
                traci.vehicle.setStop(edgeID=current_edge,duration=duration,vehID=vid, laneIndex=current_lane[-1],pos=parking_position)
                break
            except traci.exceptions.TraCIException:
                print(f"parking stop to close to break, no maneuver for {vid}")
                break
    
    def get_vehicle_by_id(self, vid) -> Vehicle:
        vehicle = next(
                    (v for v in self.vehicle_list if v.get_vehicle_id() == vid),
                    None)
        return(vehicle)
    
    def _get_vehicle_count_by_state(self, state: VehicleState) -> int:
        return(sum(1 for v in self.vehicle_list if v.get_state() == state))
    
    def set_vehicle_state(self, vid, state):
        vehicle = self.get_vehicle_by_id(vid)
        vehicle.set_state(state)


    def get_cruising_traffic_share(self):
        all_vehicles = traci.vehicle.getIDCount()
        cruising_traffic = self._get_vehicle_count_by_state(VehicleState.CRUISING_FOR_PARKING)
        
        if all_vehicles == 0:
            cruising_traffic_share = 0
        else:
            cruising_traffic_share = int(cruising_traffic / all_vehicles * 100)
        
        return(cruising_traffic_share)
    
    def remove_vehicle(self, vid):
        vehicle = self.get_vehicle_by_id(vid)
        self.vehicle_list.remove(vehicle)

    def clear_unremoved_vehicles(self):
        traci_vehicles = traci.vehicle.getIDList()
        for vehicle in self.vehicle_list:
            vid = vehicle.get_vehicle_id()
            if vid not in traci_vehicles:
                self.remove_vehicle(vid=vid)

    def get_vehicle_count(self):
        return(len(self.vehicle_list))
    
    def get_vehicles_added(self):
        return self.vehicles_added_in_current_interval
    
    def clear_vehicles_added(self):
        self.vehicles_added_in_current_interval = 0