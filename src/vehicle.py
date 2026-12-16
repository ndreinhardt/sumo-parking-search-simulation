from models import VehicleState, TimeStamps
import traci
from sumo_helper import SumoHelper
import random
from parking_area import ParkingArea

    
class Vehicle():
    def __init__(self, state, vid, target_edge, parking_duration, target_pos, sumo_helper:SumoHelper):
        self.state = state
        self.vehicle_id = vid
        self.sumo_helper = sumo_helper
        self.target_edge = target_edge
        self.observed_edges = []
        self.visited_edges = []
        self.recent_edge = None
        self.target_position = target_pos
        self.timestamps = {TimeStamps.START_OF_TRAVEL: None,
                  TimeStamps.START_OF_CRUISING: None,
                  TimeStamps.END_OF_CRUISING: None,
                  TimeStamps.PARK_IN_DONE: None,
                  TimeStamps.ABORT_CRUISING: None}
        self.parking_duration = parking_duration
        self.route = None
        self.wanted_parking_garage: ParkingArea | None = None
        #self.add_vehicle_marker()
        
        traci.vehicle.setParameter(objectID=vid,key="parking_duration",value=f"{parking_duration} min")
        traci.vehicle.setParameter(objectID=vid,key="target_edge",value=target_edge)

    def set_closest_garage(self, closest_garage_costs, closest_garage, closest_garage_distance):
        self.closest_garage = closest_garage
        self.closest_garage_distance = closest_garage_distance
        self.closest_garage_costs = closest_garage_costs
        
    def update_sumo_parameters(self, now):
        search_time = round((now - self.get_timestamp(key=TimeStamps.START_OF_CRUISING)) / 60,1)
        traci.vehicle.setParameter(self.vehicle_id,"search_time",f"{search_time} min")

        cruising_abort = round((self.get_timestamp(TimeStamps.ABORT_CRUISING) - now)/60,1)
        traci.vehicle.setParameter(objectID=self.vehicle_id,key="time_until_search_breakup",value=f"{cruising_abort} min")

    def set_route(self, route):
        self.route = route

    def set_wanted_parking_garage(self, parking_garage:ParkingArea):
        self.wanted_parking_garage = parking_garage

    def get_wanted_parking_garage(self) -> ParkingArea:
           return self.wanted_parking_garage

    def get_route(self):
        return self.route

    def get_closest_garage(self):
        return self.closest_garage

    def get_closest_garage_costs(self):
        return self.closest_garage_costs

    def get_closest_garage_distance(self):
        return self.closest_garage_distance

    def get_state(self):
        return self.state

    def get_vehicle_id(self):
        return self.vehicle_id
    
    def get_target_edge(self):
        return self.target_edge
    
    def get_observed_edges(self):
        return self.observed_edges
    
    def get_visited_edges(self):
        return self.visited_edges

    def get_parking_duration(self):
        return self.parking_duration
    
    def get_target_position(self):
        return self.target_position
    
    def get_timestamp(self, key):
        return self.timestamps[key]
    
    def validate_timestamps(self) -> bool:
        if self.timestamps[TimeStamps.START_OF_CRUISING] == None:
            print(f"{self.get_vehicle_id()}-ERR-SOC-not-set")
            return False
        if self.timestamps[TimeStamps.START_OF_TRAVEL] == None:
            print(f"{self.get_vehicle_id()}-ERR-SOT-not-set")
            return False
        if self.timestamps[TimeStamps.END_OF_CRUISING] == None:
            print(f"{self.get_vehicle_id()}-ERR-EOC-not-set")
            return False
        return True
    
    def get_cruising_time(self) -> float:
        if self.validate_timestamps():
            delta = (self.timestamps[TimeStamps.END_OF_CRUISING] - self.timestamps[TimeStamps.START_OF_CRUISING]) # pyright: ignore
            cruising_time = round((delta // 60) + ((delta % 60) / 60),2)
            return cruising_time
        else:
            return(False)
    
    def get_travel_time(self) -> float:
        if self.validate_timestamps():
            delta = (self.timestamps[TimeStamps.START_OF_CRUISING] - self.timestamps[TimeStamps.START_OF_TRAVEL]) # pyright: ignore
            travel_time = round((delta // 60) + ((delta % 60) / 60),2)
            return travel_time
        else:
            return(False)
    
    def get_cruising_time_share(self) -> float:
        full_time = self.get_cruising_time() + self.get_travel_time()
        # vehicle spawns inrange, and accepts parking area immediately
        if full_time == 0:
            return(0)
        else:
            return(round(self.get_cruising_time() / full_time * 100))
    
    def get_edge_repeatings(self, edge):
        return(self.visited_edges.count(edge))
    
    def get_distance_to_target_edge(self, edge):
        return(self.sumo_helper.get_distance_between_edges(edge1=edge,edge2=self.target_edge))
    
    def get_total_track_length(self):
        total_track_length = 0
        for edge in self.visited_edges:
            edge_length = round(traci.lane.getLength(laneID=edge + "_0")) # pyright: ignore
            total_track_length += edge_length
        return(total_track_length)

    def get_park_in_done_timestamp(self):
        return self.timestamps[TimeStamps.PARK_IN_DONE]

    def set_park_in_done_timestamp(self, timestamp):
        self.timestamps[TimeStamps.PARK_IN_DONE] = timestamp

    def set_state(self, state: VehicleState):
        self.state = state
        traci.vehicle.setParameter(objectID=self.get_vehicle_id(),key="vehicle_state",value=self.get_state())

    def set_vehicle_id(self, vid):
        self.vehicle_id = vid

    def add_visited_edge(self, edge: str):
        self.visited_edges.append(edge)
    
    def is_on_new_edge(self, edge):
        if edge != self.recent_edge:
            return True
        else:
            return False
        
    def update_edge_status(self, edge):
        self.recent_edge = edge
    
    def add_timestamp(self, key, value):
        if self.timestamps[key] == None:
            self.timestamps[key] = value
        else:
            pass
        
    def add_vehicle_marker(self):    
        seed = random.randint(0,100)
        size = 10
        try:
            traci.poi.add(color=(0,160,255,255), x=self.target_position[0]*1000, y=self.target_position[1]*1000, 
                          poiID=self.vehicle_id + str(seed), poiType="marker", width=size, height=size, layer=10)
        except:
            print("Error adding poi")

    def check_if_timestamp_exists(self,timestamp):
        if self.timestamps[timestamp] == None:
            return False
        return True