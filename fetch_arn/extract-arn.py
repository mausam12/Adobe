import json

# Path to your JSON file
file_path = 'data.json'

# Open and read the file
with open(file_path, 'r') as file:
    data = json.load(file)

# Print the data
#print(data['results'])

for i in data['results']:
    print(i['cloud_resource_id'])
